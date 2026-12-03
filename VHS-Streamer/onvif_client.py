"""
Минимальный ONVIF-клиент на стандартных библиотеках.

Функции:
    * discover_devices()   — WS-Discovery по multicast, поиск ONVIF-камер
    * OnvifDevice          — клиент одной камеры (профили, stream URI)
    * get_rtsp_urls()      — высокоуровневая обёртка: получить все RTSP-ссылки

Зависимости: только requests и xml.etree (стандартный). Никаких lxml,
zeep или WSDiscovery — чтобы не тянуть нативные библиотеки в .exe.
"""
from typing import Dict, List, Optional
import logging
import re
import socket
import time
import uuid
from base64 import b64encode
from datetime import datetime, timezone
from xml.etree import ElementTree as ET
import requests
from requests.auth import HTTPDigestAuth
logger = logging.getLogger(__name__)
WS_DISCOVERY_MULTICAST = ('239.255.255.250', 3702)
WS_DISCOVERY_PROBE_TEMPLATE = '<?xml version="1.0" encoding="UTF-8"?>\n<e:Envelope\n    xmlns:e="http://www.w3.org/2003/05/soap-envelope"\n    xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing"\n    xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"\n    xmlns:dn="http://www.onvif.org/ver10/network/wsdl">\n  <e:Header>\n    <w:MessageID>uuid:{message_id}</w:MessageID>\n    <w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>\n    <w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>\n  </e:Header>\n  <e:Body>\n    <d:Probe>\n      <d:Types>dn:NetworkVideoTransmitter</d:Types>\n    </d:Probe>\n  </e:Body>\n</e:Envelope>'

def discover_devices(timeout: float=4.0) -> List[dict]:
    """
    Ищет ONVIF-камеры в локальной сети через WS-Discovery.
    Возвращает список:
        [
          {
            "endpoint": "http://192.168.1.100/onvif/device_service",
            "address":  "http://192.168.1.100/onvif/device_service",
            "scopes":   ["onvif://www.onvif.org/name/...", ...],
            "types":    "dn:NetworkVideoTransmitter",
            "xaddrs":   "http://192.168.1.100/onvif/device_service",
            "ip":       "192.168.1.100",
            "name":     "..." (из scopes, если есть),
            "hardware": "..." (из scopes, если есть),
          },
          ...
        ]
    """
    message_id = str(uuid.uuid4())
    probe = WS_DISCOVERY_PROBE_TEMPLATE.format(message_id=message_id)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    sock.settimeout(timeout)
    try:
        sock.sendto(probe.encode('utf-8'), WS_DISCOVERY_MULTICAST)
        logger.info('WS-Discovery: probe отправлен, ждём ответы %.1f сек', timeout)
        devices: Dict[str, dict] = {}
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                break
            try:
                text = data.decode('utf-8', errors='replace')
                device = _parse_probe_match(text, addr[0])
                if device and device['endpoint'] not in devices:
                    devices[device['endpoint']] = device
                    logger.info('WS-Discovery: найдена камера %s (%s)', device['ip'], device.get('name') or 'без имени')
            except Exception as e:
                logger.debug('WS-Discovery: ошибка парсинга ответа: %s', e)
        logger.info('WS-Discovery: всего найдено %d устройств', len(devices))
        return list(devices.values())
    finally:
        sock.close()

def _parse_probe_match(xml_text: str, sender_ip: str) -> Optional[dict]:
    """Разбирает ответ ProbeMatch."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        logger.debug('WS-Discovery: XML не распарсился: %s', e)
        return None
    xaddrs = None
    for elem in root.iter():
        tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
        if tag == 'XAddrs' and elem.text:
            xaddrs = elem.text.strip()
            break
    if not xaddrs:
        return None
    endpoint = xaddrs.split()[0] if xaddrs else None
    if not endpoint:
        return None
    ip = sender_ip
    m = re.match('https?://([\\d\\.]+)', endpoint)
    if m:
        ip = m.group(1)
    scopes_text = ''
    for elem in root.iter():
        tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
        if tag == 'Scopes' and elem.text:
            scopes_text = elem.text.strip()
            break
    scopes = scopes_text.split() if scopes_text else []
    name = ''
    hardware = ''
    for sc in scopes:
        if '/name/' in sc:
            name = sc.split('/name/')[-1]
        elif '/hardware/' in sc:
            hardware = sc.split('/hardware/')[-1]
    return {'endpoint': endpoint, 'address': endpoint, 'xaddrs': xaddrs, 'scopes': scopes, 'ip': ip, 'name': name, 'hardware': hardware}

class OnvifDevice:
    """
    Клиент одной ONVIF-камеры.
    Использует SOAP-over-HTTP с WS-Security UsernameToken.
    """
    NS_SOAP = 'http://www.w3.org/2003/05/soap-envelope'
    NS_WSSE = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd'
    NS_WSU = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd'
    NS_TDS = 'http://www.onvif.org/ver10/device/wsdl'
    NS_TRT = 'http://www.onvif.org/ver10/media/wsdl'

    def __init__(self, endpoint: str, username: str='', password: str='', timeout: int=8):
        self.endpoint = endpoint
        self.username = username
        self.password = password
        self.timeout = timeout
        self._media_endpoint: Optional[str] = None

    def _ws_security_header(self) -> str:
        """Формирует WS-Security UsernameToken."""
        if not self.username:
            return ''
        nonce = uuid.uuid4().bytes
        nonce_b64 = b64encode(nonce).decode()
        created = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        import hashlib
        digest_input = nonce + created.encode() + self.password.encode()
        digest = b64encode(hashlib.sha1(digest_input).digest()).decode()
        return f'\n        <wsse:Security s:mustUnderstand="1"\n            xmlns:wsse="{self.NS_WSSE}"\n            xmlns:wsu="{self.NS_WSU}">\n          <wsse:UsernameToken>\n            <wsse:Username>{self.username}</wsse:Username>\n            <wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{digest}</wsse:Password>\n            <wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{nonce_b64}</wsse:Nonce>\n            <wsu:Created>{created}</wsu:Created>\n          </wsse:UsernameToken>\n        </wsse:Security>'

    def _soap_call(self, url: str, action: str, body_xml: str) -> ET.Element:
        """Отправляет SOAP-запрос, возвращает корневой элемент ответа."""
        envelope = f'<?xml version="1.0" encoding="UTF-8"?>\n<s:Envelope\n    xmlns:s="{self.NS_SOAP}"\n    xmlns:tds="{self.NS_TDS}"\n    xmlns:trt="{self.NS_TRT}">\n  <s:Header>\n    {self._ws_security_header()}\n  </s:Header>\n  <s:Body>\n    {body_xml}\n  </s:Body>\n</s:Envelope>'
        headers = {'Content-Type': f'application/soap+xml; charset=utf-8; action="{action}"'}
        try:
            r = requests.post(url, data=envelope.encode('utf-8'), headers=headers, timeout=self.timeout)
            if r.status_code == 401:
                r = requests.post(url, data=envelope.encode('utf-8'), headers=headers, timeout=self.timeout, auth=HTTPDigestAuth(self.username, self.password))
            r.raise_for_status()
        except requests.RequestException as e:
            raise RuntimeError(f'SOAP-запрос не удался: {e}') from e
        try:
            return ET.fromstring(r.content)
        except ET.ParseError as e:
            raise RuntimeError(f'Ответ не парсится как XML: {e}') from e

    @staticmethod
    def _find_text(root: ET.Element, local_name: str) -> Optional[str]:
        """Ищет первый элемент по local-name."""
        for elem in root.iter():
            tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
            if tag == local_name:
                return (elem.text or '').strip() or None
        return None

    def get_device_info(self) -> dict:
        """GetDeviceInformation — модель, производитель, серийник."""
        body = '\n        <tds:GetDeviceInformation/>'
        action = f'{self.NS_TDS}/GetDeviceInformation'
        try:
            root = self._soap_call(self.endpoint, action, body)
        except Exception as e:
            logger.warning('GetDeviceInformation: %s', e)
            return {}
        return {'manufacturer': self._find_text(root, 'Manufacturer') or '', 'model': self._find_text(root, 'Model') or '', 'firmware': self._find_text(root, 'FirmwareVersion') or '', 'serial': self._find_text(root, 'SerialNumber') or '', 'hardware': self._find_text(root, 'HardwareId') or ''}

    def _get_media_endpoint(self) -> str:
        """Возвращает media endpoint (может отличаться от device endpoint)."""
        if self._media_endpoint:
            return self._media_endpoint
        body = '\n        <tds:GetCapabilities>\n          <tds:Category>Media</tds:Category>\n        </tds:GetCapabilities>'
        action = f'{self.NS_TDS}/GetCapabilities'
        try:
            root = self._soap_call(self.endpoint, action, body)
            media_xaddr = self._find_text(root, 'XAddr')
            if media_xaddr:
                self._media_endpoint = media_xaddr
                return media_xaddr
        except Exception as e:
            logger.debug('GetCapabilities: %s', e)
        self._media_endpoint = self.endpoint
        return self.endpoint

    def get_profiles(self) -> List[dict]:
        """GetProfiles — список медиа-профилей камеры."""
        url = self._get_media_endpoint()
        body = '<trt:GetProfiles/>'
        action = f'{self.NS_TRT}/GetProfiles'
        try:
            root = self._soap_call(url, action, body)
        except Exception as e:
            logger.warning('GetProfiles: %s', e)
            return []
        profiles = []
        for elem in root.iter():
            tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
            if tag == 'Profiles':
                token = elem.attrib.get('token', '')
                name = ''
                for child in elem:
                    ctag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                    if ctag == 'Name' and child.text:
                        name = child.text.strip()
                        break
                if token:
                    profiles.append({'token': token, 'name': name or token})
        return profiles

    def get_stream_uri(self, profile_token: str) -> Optional[str]:
        """GetStreamUri — RTSP-адрес для профиля."""
        url = self._get_media_endpoint()
        body = f'\n        <trt:GetStreamUri>\n          <trt:StreamSetup>\n            <trt:Stream>RTP-Unicast</trt:Stream>\n            <trt:Transport>\n              <trt:Protocol>RTSP</trt:Protocol>\n            </trt:Transport>\n          </trt:StreamSetup>\n          <trt:ProfileToken>{profile_token}</trt:ProfileToken>\n        </trt:GetStreamUri>'
        action = f'{self.NS_TRT}/GetStreamUri'
        try:
            root = self._soap_call(url, action, body)
        except Exception as e:
            logger.warning('GetStreamUri: %s', e)
            return None
        return self._find_text(root, 'Uri')

def get_rtsp_urls(endpoint: str, username: str='', password: str='') -> dict:
    """
    Универсальная функция для UI: подключается к камере, собирает
    всю информацию и возвращает:
        {
          "ok": True/False,
          "error": "...",
          "device_info": {...},
          "profiles": [
            {"token": "...", "name": "...", "rtsp_url": "rtsp://..."},
            ...
          ],
        }
    """
    result = {'ok': False, 'error': None, 'device_info': {}, 'profiles': []}
    try:
        device = OnvifDevice(endpoint, username, password)
        result['device_info'] = device.get_device_info()
        profiles = device.get_profiles()
        if not profiles:
            result['error'] = 'Камера не вернула ни одного профиля'
            return result
        for p in profiles:
            uri = device.get_stream_uri(p['token'])
            result['profiles'].append({'token': p['token'], 'name': p['name'], 'rtsp_url': uri or ''})
        result['ok'] = True
    except Exception as e:
        logger.exception('Ошибка ONVIF: %s', e)
        result['error'] = str(e)
    return result
