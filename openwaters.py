"""
Tang 1 thu vi tri tau: Open Waters AIS API (https://openwaters.io/ais/), goi tu server.

Chi dung thu vien chuan. Goi an danh `GET /v1/vessels?mmsi=a,b,...` toi da 10 MMSI moi lan,
timeout 1 giay, khong thu lai; lo loi thi ca 10 tau chuyen sang tang 2 (tien ich Chrome).
429 -> dung tang 1 cho het luot nay va ton trong Retry-After cho cac luot sau.

Module cung chua bang quy ve mot dang (co quoc gia -> ma ISO alpha-2, nav_status -> chu
tieng Anh chuan) dung chung cho ca hai nguon khi server luu.
"""

from __future__ import annotations

import http.client
import json
import math
import re
import socket
import threading
import time
import unicodedata
from collections import deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus, urlsplit

DEFAULT_BASE_URL = "https://ais.openwaters.io"
USER_AGENT = "trade-tracking-ais/1.0"
BATCH_SIZE = 10
REQUEST_TIMEOUT = 1.0
STALE_SECONDS = 6 * 3600
LIST_QUERIES_PER_MINUTE = 20
MAX_RESPONSE_BYTES = 2_000_000
MAX_PACING_WAIT = 300.0  # tong thoi gian cho nhip 20 lan/phut trong mot luot; qua thi phan con lai sang tang 2
DEFAULT_RETRY_AFTER = 60
MAX_RETRY_AFTER = 24 * 3600
COORDINATE_SOURCE = "openwaters_api"
AIS_SOURCE = "openwaters"
DESTINATION_MAX = 60

# --- Quy ve mot dang -------------------------------------------------------------------

NAV_STATUS_TEXT = {
    0: "Underway Using Engine",
    1: "At Anchor",
    2: "Not Under Command",
    3: "Restricted Manoeuvrability",
    4: "Constrained By Her Draught",
    5: "Moored",
    6: "Aground",
    7: "Engaged In Fishing",
    8: "Underway Sailing",
}


def _fold(value: str) -> str:
    """Bo dau, ha chu thuong, bo dau cau, gom khoang trang de so khop ten."""
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"[.,'’()\-/_]", " ", text)
    return " ".join(text.split())


NAV_STATUS_ALIASES = {_fold(text): text for text in NAV_STATUS_TEXT.values()}
NAV_STATUS_ALIASES.update({
    _fold("Under way using engine"): NAV_STATUS_TEXT[0],
    _fold("Underway by engine"): NAV_STATUS_TEXT[0],
    _fold("Restricted Maneuverability"): NAV_STATUS_TEXT[3],
    _fold("Restricted Manoeuvrability"): NAV_STATUS_TEXT[3],
    _fold("Restricted in ability to manoeuvre"): NAV_STATUS_TEXT[3],
    _fold("Constrained by draught"): NAV_STATUS_TEXT[4],
    _fold("Constrained by her draft"): NAV_STATUS_TEXT[4],
    _fold("Engaged in fishing"): NAV_STATUS_TEXT[7],
    _fold("Fishing"): NAV_STATUS_TEXT[7],
    _fold("Under way sailing"): NAV_STATUS_TEXT[8],
    _fold("Sailing"): NAV_STATUS_TEXT[8],
    _fold("Anchored"): NAV_STATUS_TEXT[1],
})
# Nhan khong phai trang thai hanh trinh (vd "Class B" la loai thiet bi AIS) -> null.
NAV_STATUS_NOT_STATUS = {_fold(t) for t in ("Class B", "Class A", "Not defined", "Undefined", "Unknown",
                                             "Default", "N/A", "-")}


def canonical_nav_status(value):
    """Ma AIS (so nguyen) hoac chu MarineTraffic -> chu tieng Anh chuan; khong ro thi null.

    Chu chi co tren MarineTraffic (vd "Stopped") giu nguyen de khong mat thong tin.
    """
    if type(value) is int:
        return NAV_STATUS_TEXT.get(value)
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text:
        return None
    if text.isdigit():
        return NAV_STATUS_TEXT.get(int(text)) if len(text) <= 2 else None
    folded = _fold(text)
    if folded in NAV_STATUS_NOT_STATUS:
        return None
    return NAV_STATUS_ALIASES.get(folded, text)


# Ma ISO 3166-1 alpha-2 kem ten tieng Anh va cac bien the MarineTraffic hay dung.
_COUNTRIES = """
AD Andorra
AE United Arab Emirates|UAE
AF Afghanistan
AG Antigua and Barbuda|Antigua Barbuda|Antigua
AI Anguilla
AL Albania
AM Armenia
AO Angola
AQ Antarctica
AR Argentina
AS American Samoa
AT Austria
AU Australia
AW Aruba
AX Aland Islands|Aland
AZ Azerbaijan
BA Bosnia and Herzegovina|Bosnia
BB Barbados
BD Bangladesh
BE Belgium
BF Burkina Faso
BG Bulgaria
BH Bahrain
BI Burundi
BJ Benin
BL Saint Barthelemy|St Barthelemy
BM Bermuda
BN Brunei|Brunei Darussalam
BO Bolivia|Bolivia Plurinational State of
BQ Bonaire|Bonaire Sint Eustatius and Saba|Caribbean Netherlands
BR Brazil
BS Bahamas|The Bahamas
BT Bhutan
BV Bouvet Island
BW Botswana
BY Belarus
BZ Belize
CA Canada
CC Cocos Islands|Cocos Keeling Islands
CD Congo Democratic Republic|Democratic Republic of the Congo|DR Congo|Congo DR|Congo Kinshasa|Zaire
CF Central African Republic
CG Congo|Republic of the Congo|Congo Republic|Congo Brazzaville
CH Switzerland
CI Ivory Coast|Cote d'Ivoire|Cote dIvoire
CK Cook Islands|Cook Is
CL Chile
CM Cameroon
CN China|People's Republic of China|PR China
CO Colombia
CR Costa Rica
CU Cuba
CV Cape Verde|Cabo Verde
CW Curacao
CX Christmas Island
CY Cyprus
CZ Czech Republic|Czechia
DE Germany
DJ Djibouti
DK Denmark
DM Dominica
DO Dominican Republic
DZ Algeria
EC Ecuador
EE Estonia
EG Egypt
EH Western Sahara
ER Eritrea
ES Spain|Canary Islands
ET Ethiopia
FI Finland
FJ Fiji
FK Falkland Islands|Falklands|Falkland Islands Malvinas
FM Micronesia|Federated States of Micronesia|Micronesia Federated States of
FO Faroe Islands|Faroe Is|Faroes
FR France
GA Gabon
GB United Kingdom|UK|Great Britain|Britain|England|Scotland|Wales|Northern Ireland
GD Grenada
GE Georgia
GF French Guiana
GG Guernsey
GH Ghana
GI Gibraltar
GL Greenland
GM Gambia|The Gambia
GN Guinea
GP Guadeloupe
GQ Equatorial Guinea
GR Greece
GS South Georgia|South Georgia and the South Sandwich Islands
GT Guatemala
GU Guam
GW Guinea Bissau
GY Guyana
HK Hong Kong|Hong Kong China|Hong Kong SAR
HM Heard Island and McDonald Islands
HN Honduras
HR Croatia
HT Haiti
HU Hungary
ID Indonesia
IE Ireland
IL Israel
IM Isle of Man
IN India
IO British Indian Ocean Territory
IQ Iraq
IR Iran|Islamic Republic of Iran|Iran Islamic Republic of
IS Iceland
IT Italy
JE Jersey
JM Jamaica
JO Jordan
JP Japan
KE Kenya
KG Kyrgyzstan
KH Cambodia
KI Kiribati
KM Comoros
KN Saint Kitts and Nevis|St Kitts and Nevis|St Kitts Nevis|Saint Kitts Nevis
KP North Korea|Korea DPR|DPR Korea|Democratic People's Republic of Korea|Korea Democratic People's Republic of
KR Korea|South Korea|Republic of Korea|Korea Republic of|Korea Republic|Korea South
KW Kuwait
KY Cayman Islands|Cayman Is|Cayman
KZ Kazakhstan
LA Laos|Lao|Lao People's Democratic Republic|Lao PDR
LB Lebanon
LC Saint Lucia|St Lucia
LI Liechtenstein
LK Sri Lanka
LR Liberia
LS Lesotho
LT Lithuania
LU Luxembourg
LV Latvia
LY Libya
MA Morocco
MC Monaco
MD Moldova|Republic of Moldova|Moldova Republic of
ME Montenegro
MF Saint Martin|St Martin|Saint Martin French part
MG Madagascar
MH Marshall Islands|Marshall Is
MK North Macedonia|Macedonia
ML Mali
MM Myanmar|Burma
MN Mongolia
MO Macao|Macau|Macao China
MP Northern Mariana Islands
MQ Martinique
MR Mauritania
MS Montserrat
MT Malta
MU Mauritius
MV Maldives
MW Malawi
MX Mexico
MY Malaysia
MZ Mozambique
NA Namibia
NC New Caledonia
NE Niger
NF Norfolk Island
NG Nigeria
NI Nicaragua
NL Netherlands|The Netherlands|Holland
NO Norway
NP Nepal
NR Nauru
NU Niue
NZ New Zealand
OM Oman
PA Panama
PE Peru
PF French Polynesia|Tahiti
PG Papua New Guinea
PH Philippines
PK Pakistan
PL Poland
PM Saint Pierre and Miquelon|St Pierre and Miquelon
PN Pitcairn|Pitcairn Islands
PR Puerto Rico
PS Palestine|State of Palestine
PT Portugal|Madeira|Azores
PW Palau
PY Paraguay
QA Qatar
RE Reunion
RO Romania
RS Serbia
RU Russia|Russian Federation
RW Rwanda
SA Saudi Arabia
SB Solomon Islands|Solomon Is
SC Seychelles
SD Sudan
SE Sweden
SG Singapore
SH Saint Helena|St Helena|Saint Helena Ascension and Tristan da Cunha
SI Slovenia
SJ Svalbard and Jan Mayen|Svalbard
SK Slovakia
SL Sierra Leone
SM San Marino
SN Senegal
SO Somalia
SR Suriname
SS South Sudan
ST Sao Tome and Principe|Sao Tome|Sao Tome Principe
SV El Salvador
SX Sint Maarten|Sint Maarten Dutch part
SY Syria|Syrian Arab Republic
SZ Eswatini|Swaziland
TC Turks and Caicos Islands|Turks and Caicos|Turks Caicos Islands
TD Chad
TF French Southern Territories|Kerguelen Islands
TG Togo
TH Thailand
TJ Tajikistan
TK Tokelau
TL Timor Leste|East Timor
TM Turkmenistan
TN Tunisia
TO Tonga
TR Turkey|Turkiye
TT Trinidad and Tobago|Trinidad Tobago|Trinidad
TV Tuvalu
TW Taiwan|Taiwan Province of China|Chinese Taipei|Taiwan China
TZ Tanzania|United Republic of Tanzania|Tanzania United Republic of
UA Ukraine
UG Uganda
UM United States Minor Outlying Islands
US United States|USA|United States of America|U S A|US
UY Uruguay
UZ Uzbekistan
VA Vatican|Holy See|Vatican City
VC Saint Vincent and the Grenadines|Saint Vincent and Grenadines|St Vincent and Grenadines|St Vincent and the Grenadines|St Vincent Grenadines|Saint Vincent
VE Venezuela|Venezuela Bolivarian Republic of
VG British Virgin Islands|Virgin Islands British|BVI
VI US Virgin Islands|Virgin Islands US|United States Virgin Islands
VN Vietnam|Viet Nam
VU Vanuatu
WF Wallis and Futuna
WS Samoa
YE Yemen
YT Mayotte
ZA South Africa
ZM Zambia
ZW Zimbabwe
"""

ISO_ALPHA2 = set()
FLAG_NAME_TO_CODE = {}
for _line in _COUNTRIES.strip().splitlines():
    _code, _names = _line.split(" ", 1)
    ISO_ALPHA2.add(_code)
    for _name in _names.split("|"):
        _key = _fold(_name)
        _key = re.sub(r"^(?:saint|st) ", "st ", _key)
        FLAG_NAME_TO_CODE.setdefault(_key, _code)
# Ma tam dung cho Kosovo trong AIS/MarineTraffic.
ISO_ALPHA2.add("XK")
FLAG_NAME_TO_CODE["kosovo"] = "XK"


def canonical_flag(value):
    """Co tau -> ma ISO 3166-1 alpha-2 viet hoa ("Vietnam" -> "VN", "vn" -> "VN"); khong ro thi null."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or len(text) > 80:
        return None
    if len(text) == 2 and text.isascii() and text.isalpha():
        code = text.upper()
        return code if code in ISO_ALPHA2 else None
    key = re.sub(r"^(?:saint|st) ", "st ", _fold(text))
    if key.startswith("the "):
        key = key[4:]
    return FLAG_NAME_TO_CODE.get(key)


def valid_imo(value):
    text = str(value).strip() if type(value) in (int, str) else ""
    if not re.fullmatch(r"[1-9][0-9]{6}", text):
        return None
    check = sum(int(d) * w for d, w in zip(text[:6], range(7, 1, -1))) % 10
    return text if check == int(text[6]) else None


def normalized_name(value) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFKC", value).upper().split())


# --- Goi API ---------------------------------------------------------------------------

class OpenWatersError(Exception):
    pass


class RateLimited(OpenWatersError):
    def __init__(self, retry_after):
        super().__init__(f"429 Too Many Requests (Retry-After {retry_after} giay)")
        self.retry_after = retry_after


_STATE_LOCK = threading.Lock()
_REQUEST_TIMES = deque()  # time.monotonic() cua cac lan goi trong 60 giay gan nhat
_BLOCKED_UNTIL = 0.0      # time.time(); > hien tai thi khong goi tang 1


def reset_state() -> None:
    """Chi dung cho test: xoa nhip goi va moc Retry-After."""
    global _BLOCKED_UNTIL
    with _STATE_LOCK:
        _REQUEST_TIMES.clear()
        _BLOCKED_UNTIL = 0.0


def blocked_until() -> float:
    with _STATE_LOCK:
        return _BLOCKED_UNTIL


def _set_blocked(retry_after: int) -> None:
    global _BLOCKED_UNTIL
    with _STATE_LOCK:
        _BLOCKED_UNTIL = max(_BLOCKED_UNTIL, time.time() + retry_after)


def parse_retry_after(value) -> int:
    if isinstance(value, str) and value.strip():
        text = value.strip()
        if text.isdigit():
            seconds = int(text)
        else:
            try:
                when = parsedate_to_datetime(text)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                seconds = math.ceil(when.timestamp() - time.time())
            except (TypeError, ValueError, IndexError, OverflowError):
                seconds = DEFAULT_RETRY_AFTER
        return max(1, min(MAX_RETRY_AFTER, seconds))
    return DEFAULT_RETRY_AFTER


def _next_slot_wait() -> float | None:
    with _STATE_LOCK:
        now = time.monotonic()
        while _REQUEST_TIMES and now - _REQUEST_TIMES[0] >= 60:
            _REQUEST_TIMES.popleft()
        if len(_REQUEST_TIMES) < LIST_QUERIES_PER_MINUTE:
            return 0.0
        return max(0.0, round(60.0 - (now - _REQUEST_TIMES[0]) + 0.01, 2))


def _wait_for_slot(budget_deadline: float, wait: bool = True) -> bool:
    """Giu nhip toi da LIST_QUERIES_PER_MINUTE lan/phut (dung chung moi luot). False neu het ngan sach cho."""
    while True:
        with _STATE_LOCK:
            now = time.monotonic()
            while _REQUEST_TIMES and now - _REQUEST_TIMES[0] >= 60:
                _REQUEST_TIMES.popleft()
            if len(_REQUEST_TIMES) < LIST_QUERIES_PER_MINUTE:
                _REQUEST_TIMES.append(now)
                return True
            delay = 60 - (now - _REQUEST_TIMES[0]) + 0.01
        if not wait or now + delay > budget_deadline:
            return False
        time.sleep(delay)


class Client:
    """Mot ket noi keep-alive dung lai cho moi lo trong mot luot (do tre do duoc 0,6-0,7 giay)."""

    def __init__(self, base_url=DEFAULT_BASE_URL, timeout=REQUEST_TIMEOUT):
        parts = urlsplit(base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("Dia chi Open Waters khong hop le")
        self.scheme, self.host, self.port = parts.scheme, parts.hostname, parts.port
        self.prefix = parts.path.rstrip("/")
        self.timeout = timeout
        self.conn = None

    def _connection(self):
        if self.conn is None:
            cls = http.client.HTTPSConnection if self.scheme == "https" else http.client.HTTPConnection
            self.conn = cls(self.host, self.port, timeout=self.timeout)
        return self.conn

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            finally:
                self.conn = None

    def fetch(self, mmsis):
        """Tra dict mmsi -> feature. Loi mang/HTTP -> OpenWatersError; 429 -> RateLimited."""
        path = f"{self.prefix}/v1/vessels?mmsi={','.join(mmsis)}"
        headers = {"User-Agent": USER_AGENT, "Accept": "application/geo+json, application/json"}
        try:
            conn = self._connection()
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if response.will_close:
                self.close()
        except (OSError, http.client.HTTPException) as exc:
            self.close()
            reason = "timeout" if isinstance(exc, TimeoutError) else type(exc).__name__
            raise OpenWatersError(f"loi ket noi ({reason})") from None
        if response.status == 429:
            self.close()
            raise RateLimited(parse_retry_after(response.getheader("Retry-After")))
        if response.status != 200:
            raise OpenWatersError(f"HTTP {response.status}")
        if len(body) > MAX_RESPONSE_BYTES:
            raise OpenWatersError("phan hoi qua lon")
        try:
            data = json.loads(body)
        except ValueError:
            raise OpenWatersError("phan hoi khong phai JSON") from None
        features = data.get("features") if isinstance(data, dict) else None
        if not isinstance(features, list):
            raise OpenWatersError("phan hoi thieu features")
        wanted = set(mmsis)
        found = {}
        for feature in features:
            if not isinstance(feature, dict) or not isinstance(feature.get("properties"), dict):
                continue
            mmsi = str(feature["properties"].get("mmsi", feature.get("id", "")))
            if mmsi not in wanted:
                continue
            previous = found.get(mmsi)
            if previous is None or (_seen_epoch(feature["properties"].get("seen")) or 0) > (
                    _seen_epoch(previous["properties"].get("seen")) or 0):
                found[mmsi] = feature
        return found

    def _get_features(self, path):
        headers = {"User-Agent": USER_AGENT, "Accept": "application/geo+json, application/json"}
        try:
            conn = self._connection()
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if response.will_close:
                self.close()
        except (TimeoutError, socket.timeout):
            self.close()
            raise
        except (OSError, http.client.HTTPException) as exc:
            self.close()
            raise OpenWatersError(f"loi ket noi ({type(exc).__name__})") from None
        if response.status == 429:
            self.close()
            raise RateLimited(parse_retry_after(response.getheader("Retry-After")))
        if response.status != 200:
            raise OpenWatersError(f"HTTP {response.status}")
        if len(body) > MAX_RESPONSE_BYTES:
            raise OpenWatersError("phan hoi qua lon")
        try:
            data = json.loads(body)
        except ValueError:
            raise OpenWatersError("phan hoi khong phai JSON") from None
        features = data.get("features") if isinstance(data, dict) else None
        if not isinstance(features, list):
            raise OpenWatersError("phan hoi thieu features")
        return features

    def _search(self, query=None, mmsi=None, max_results=20, max_wait=0.5, now=None):
        mmsi_text = str(mmsi).strip() if type(mmsi) in (int, str) else ""
        query_text = " ".join(str(query).split()) if type(query) in (int, str) else ""
        target_mmsi = None
        rank_query = ""
        if re.fullmatch(r"[0-9]{9}", mmsi_text):
            target_mmsi = mmsi_text
            path = f"{self.prefix}/v1/vessels?mmsi={target_mmsi}"
            if query_text and query_text != target_mmsi:
                rank_query = query_text
        elif re.fullmatch(r"[0-9]{9}", query_text):
            target_mmsi = query_text
            path = f"{self.prefix}/v1/vessels?mmsi={target_mmsi}"
        elif query_text:
            path = f"{self.prefix}/v1/vessels?q={quote_plus(query_text)}"
            rank_query = query_text
        else:
            return {"ok": False, "candidates": [], "reason": "empty", "error": None, "retry_after": None}

        wall_now = time.time()
        until = blocked_until()
        if until > wall_now:
            return {
                "ok": False,
                "candidates": [],
                "reason": "blocked",
                "error": "Open Waters: dang cho het Retry-After (429)",
                "retry_after": max(0.0, round(until - wall_now, 2)),
            }

        wait_seconds = 0.0 if max_wait is None else max(0.0, float(max_wait))
        if not _wait_for_slot(time.monotonic() + wait_seconds, wait=wait_seconds > 0.0):
            return {
                "ok": False,
                "candidates": [],
                "reason": "rate_limited",
                "error": "Open Waters: vuot nhip 20 lan/phut",
                "retry_after": _next_slot_wait(),
            }

        try:
            features = self._get_features(path)
        except (TimeoutError, socket.timeout):
            return {
                "ok": False,
                "candidates": [],
                "reason": "timeout",
                "error": "Open Waters: loi ket noi (timeout)",
                "retry_after": None,
            }
        except RateLimited as exc:
            _set_blocked(exc.retry_after)
            return {
                "ok": False,
                "candidates": [],
                "reason": "rate_limited",
                "error": f"Open Waters: {exc}",
                "retry_after": float(exc.retry_after),
            }
        except (OpenWatersError, OSError, http.client.HTTPException) as exc:
            return {
                "ok": False,
                "candidates": [],
                "reason": "error",
                "error": f"Open Waters: {exc}",
                "retry_after": None,
            }

        check_now = time.time() if now is None else float(now)
        now_iso = datetime.fromtimestamp(check_now, timezone.utc).astimezone().isoformat(timespec="seconds")

        deduped = {}
        anon_features = []
        for feature in features:
            if not isinstance(feature, dict) or not isinstance(feature.get("properties"), dict):
                continue
            props = feature["properties"]
            raw_mmsi = props.get("mmsi", feature.get("id"))
            cand_mmsi = str(raw_mmsi).strip() if raw_mmsi is not None else ""
            if cand_mmsi:
                prev = deduped.get(cand_mmsi)
                if prev is None or (_seen_epoch(props.get("seen")) or 0) > (
                        _seen_epoch(prev["properties"].get("seen")) or 0):
                    deduped[cand_mmsi] = feature
            else:
                anon_features.append(feature)

        ranked = []
        folded_query = _fold(rank_query) if rank_query else ""
        for feature in list(deduped.values()) + anon_features:
            candidate, seen_epoch = _feature_to_candidate(feature, now_iso, check_now)
            ranked.append((_candidate_sort_key(candidate, folded_query, target_mmsi, seen_epoch), candidate))
        ranked.sort(key=lambda item: item[0])

        limit = max(0, int(max_results)) if max_results is not None else len(ranked)
        candidates = [item[1] for item in ranked[:limit]]
        if not candidates:
            return {"ok": False, "candidates": [], "reason": "empty", "error": None, "retry_after": None}
        has_fresh = any(
            c["lat"] is not None and c["lon"] is not None and not c["stale"]
            for c in candidates
        )
        if has_fresh:
            return {"ok": True, "candidates": candidates, "reason": None, "error": None, "retry_after": None}
        return {"ok": False, "candidates": candidates, "reason": "stale", "error": None, "retry_after": None}

    def search(self, query=None, mmsi=None, max_results=20, max_wait=0.5):
        """Tra cuu tau theo MMSI (9 so) hoac ten qua Open Waters."""
        return self._search(query=query, mmsi=mmsi, max_results=max_results, max_wait=max_wait)


# --- Chuyen feature -> ban ghi ingest -------------------------------------------------

def _iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _seen_epoch(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()


def _number(value, low, high, unavailable=()):
    if type(value) not in (int, float) or not math.isfinite(value) or value in unavailable:
        return None
    return value if low <= value <= high else None


def _short_text(value, limit):
    if not isinstance(value, str):
        return None
    text = " ".join(value.replace("@", " ").split())
    return text[:limit].rstrip() or None


def empty_record(vessel, error):
    return {"mmsi": str(vessel["mmsi"]), "name": vessel.get("name"), "status": "error", "error": error,
            "ais_received_at": None, "lat": None, "lon": None, "coordinate_source": COORDINATE_SOURCE,
            "ais_source": AIS_SOURCE}


def feature_to_record(feature, vessel, read_at, now=None):
    """Feature GeoJSON cua Open Waters -> (ban ghi ingest, nhom) voi nhom in ok/stale/error.

    Khoa giong ban ghi cua tien ich; bo eta (khong co nam), khong co cang di/ATD.
    """
    now = time.time() if now is None else now
    props = feature.get("properties") or {}
    geometry = feature.get("geometry") or {}
    coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
    lon = lat = None
    if isinstance(coords, list) and len(coords) >= 2:
        lon = _number(coords[0], -180, 180)
        lat = _number(coords[1], -90, 90)  # 91/181 = "khong co" trong AIS, nam ngoai khoang nen thanh null
    seen_epoch = _seen_epoch(props.get("seen"))
    if lat is None or lon is None:
        return empty_record(vessel, "Open Waters: khong co toa do hop le"), "error"
    if seen_epoch is None:
        return empty_record(vessel, "Open Waters: thieu thoi diem AIS"), "error"
    our_name = vessel.get("name")
    their_name = props.get("name") if isinstance(props.get("name"), str) else None
    record = {
        "mmsi": str(vessel["mmsi"]),
        "name": our_name if isinstance(our_name, str) and our_name.strip() else _short_text(their_name, 120),
        "status": "ok",
        "error": None,
        "lat": lat,
        "lon": lon,
        "coordinate_source": COORDINATE_SOURCE,
        "ais_received_at": datetime.fromtimestamp(seen_epoch, timezone.utc).isoformat(timespec="seconds"),
        "position_read_at": read_at,
        "speed_kn": _number(props.get("sog"), 0, 102.2),
        "course_deg": _number(props.get("cog"), 0, 359.9),
        "heading_deg": _number(props.get("heading"), 0, 359, unavailable=(511,)),
        "nav_status": canonical_nav_status(props.get("nav_status")),
        "draught_m": _number(props.get("draught"), 0.1, 25.5),
        "destination_port": _short_text(props.get("destination"), DESTINATION_MAX),
        "imo": valid_imo(props.get("imo")),
        "callsign": _short_text(props.get("callsign"), 15),
        "flag": canonical_flag(props.get("flag")),
        "ais_type": props.get("type") if type(props.get("type")) is int and 1 <= props["type"] <= 99 else None,
        "ais_source": AIS_SOURCE,
    }
    if their_name and normalized_name(our_name) and normalized_name(their_name) != normalized_name(our_name):
        record["name_mismatch"] = True
        record["source_name"] = _short_text(their_name, 120)
    category = "stale" if now - seen_epoch > STALE_SECONDS else "ok"
    return record, category


def _feature_to_candidate(feature, now_iso: str, check_now: float):
    props = feature.get("properties") or {}
    geometry = feature.get("geometry") or {}
    raw_mmsi = props.get("mmsi", feature.get("id"))
    mmsi_val = str(raw_mmsi).strip() if raw_mmsi is not None else ""
    mmsi_val = mmsi_val or None
    raw_name = _short_text(props.get("name"), 120)
    vessel = {"mmsi": mmsi_val or "", "name": raw_name}
    record, _category = feature_to_record(feature, vessel, now_iso, check_now)

    seen_epoch = _seen_epoch(props.get("seen"))
    if record.get("status") == "ok":
        lat = record["lat"]
        lon = record["lon"]
        name = record.get("name")
        ais_type = record.get("ais_type")
        flag = record.get("flag")
        imo = record.get("imo")
        callsign = record.get("callsign")
        speed_kn = record.get("speed_kn")
        course_deg = record.get("course_deg")
        heading_deg = record.get("heading_deg")
        nav_status = record.get("nav_status")
        draught_m = record.get("draught_m")
        destination_port = record.get("destination_port")
        position_read_at = record.get("ais_received_at")
    else:
        coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
        lon = lat = None
        if isinstance(coords, list) and len(coords) >= 2:
            lon = _number(coords[0], -180, 180)
            lat = _number(coords[1], -90, 90)
        name = raw_name
        ais_type = props.get("type") if type(props.get("type")) is int and 1 <= props["type"] <= 99 else None
        flag = canonical_flag(props.get("flag"))
        imo = valid_imo(props.get("imo"))
        callsign = _short_text(props.get("callsign"), 15)
        speed_kn = _number(props.get("sog"), 0, 102.2)
        course_deg = _number(props.get("cog"), 0, 359.9)
        heading_deg = _number(props.get("heading"), 0, 359, unavailable=(511,))
        nav_status = canonical_nav_status(props.get("nav_status"))
        draught_m = _number(props.get("draught"), 0.1, 25.5)
        destination_port = _short_text(props.get("destination"), DESTINATION_MAX)
        position_read_at = (
            datetime.fromtimestamp(seen_epoch, timezone.utc).isoformat(timespec="seconds")
            if seen_epoch is not None else None
        )

    has_coords = lat is not None and lon is not None
    age_seconds = max(0, int(check_now - seen_epoch)) if seen_epoch is not None else None
    is_stale = (not has_coords) or (seen_epoch is None) or (check_now - seen_epoch > STALE_SECONDS)
    if not has_coords:
        position_error = "khong co toa do"
    elif is_stale:
        position_error = "du lieu cu hon 6 gio"
    else:
        position_error = None

    candidate = {
        "shipid": None,
        "mmsi": mmsi_val,
        "name": name,
        "lat": lat,
        "lon": lon,
        "coordinate_source": COORDINATE_SOURCE if has_coords else None,
        "position_read_at": position_read_at,
        "ais_age_seconds_at_read": age_seconds,
        "ais_age_read_at": now_iso,
        "position_error": position_error,
        "stale": is_stale,
        "ais_type": ais_type,
        "flag": flag,
        "imo": imo,
        "callsign": callsign,
        "speed_kn": speed_kn,
        "course_deg": course_deg,
        "heading_deg": heading_deg,
        "nav_status": nav_status,
        "draught_m": draught_m,
        "destination_port": destination_port,
    }
    return candidate, seen_epoch


def _candidate_sort_key(candidate, folded_query: str, target_mmsi: str | None, seen_epoch: float | None):
    if folded_query:
        cand_folded = _fold(candidate["name"]) if isinstance(candidate.get("name"), str) else ""
        if cand_folded == folded_query:
            name_rank = 0
        elif cand_folded and folded_query in cand_folded:
            name_rank = 1
        else:
            name_rank = 2
    else:
        name_rank = 0
    mmsi_rank = 0 if (target_mmsi and candidate.get("mmsi") == target_mmsi) else 1
    stale_rank = 1 if candidate.get("stale") else 0
    freshness = -(seen_epoch or 0.0)
    return (name_rank, mmsi_rank, stale_rank, freshness)


def search_vessels(query=None, mmsi=None, *, base_url=None, timeout=REQUEST_TIMEOUT,
                   client=None, max_results=20, max_wait=0.5, now=None):
    """Tra cuu tang 1 (Open Waters) theo MMSI hoac ten tau."""
    owns_client = client is None
    if owns_client:
        client = Client(base_url or DEFAULT_BASE_URL, timeout=timeout)
    try:
        if hasattr(client, "_search"):
            return client._search(query=query, mmsi=mmsi, max_results=max_results, max_wait=max_wait, now=now)
        return client.search(query=query, mmsi=mmsi, max_results=max_results, max_wait=max_wait)
    finally:
        if owns_client:
            client.close()


def collect(vessels, base_url=DEFAULT_BASE_URL, timeout=REQUEST_TIMEOUT, now=None,
            pacing_budget=MAX_PACING_WAIT):
    """Doc tang 1 cho danh sach tau ({mmsi, name, ...}).

    Tra (records, summary). summary: ok/stale/missing/errors la danh sach MMSI, tier2 la danh
    sach tau (dict goc) can tang 2, rate_limited, blocked. Khong cham database.
    """
    records, summary = [], {"ok": [], "stale": [], "missing": [], "errors": [], "tier2": [],
                            "rate_limited": False, "blocked": False, "requests": 0}
    def fail(batch, error, bucket="errors"):
        for vessel in batch:
            records.append(empty_record(vessel, error))
            summary[bucket].append(str(vessel["mmsi"]))
            summary["tier2"].append(vessel)

    unique, seen_mmsi, invalid = [], set(), []
    for vessel in vessels:
        mmsi = str(vessel.get("mmsi") or "")
        if mmsi in seen_mmsi:
            continue
        seen_mmsi.add(mmsi)
        (unique if re.fullmatch(r"[0-9]{9}", mmsi) else invalid).append(vessel)
    if invalid:
        fail(invalid, "Open Waters: MMSI khong hop le de tra")
    if not unique:
        return records, summary

    if blocked_until() > time.time():
        summary["blocked"] = True
        fail(unique, "Open Waters: dang cho het Retry-After (429)")
        return records, summary

    client = Client(base_url, timeout)
    budget_deadline = time.monotonic() + pacing_budget
    try:
        for start in range(0, len(unique), BATCH_SIZE):
            batch = unique[start:start + BATCH_SIZE]
            if summary["rate_limited"]:
                fail(batch, "Open Waters: da dung sau 429 trong luot nay")
                continue
            if not _wait_for_slot(budget_deadline):
                fail(batch, "Open Waters: vuot nhip 20 lan/phut, chuyen tang 2")
                continue
            summary["requests"] += 1
            try:
                found = client.fetch([str(v["mmsi"]) for v in batch])
            except RateLimited as exc:
                summary["rate_limited"] = True
                _set_blocked(exc.retry_after)
                fail(batch, f"Open Waters: {exc}")
                continue
            except OpenWatersError as exc:
                fail(batch, f"Open Waters: {exc}")
                continue
            read_at = _iso_now()
            check_now = time.time() if now is None else now
            for vessel in batch:
                feature = found.get(str(vessel["mmsi"]))
                if feature is None:
                    records.append(empty_record(vessel, "Open Waters: khong co du lieu tau nay"))
                    summary["missing"].append(str(vessel["mmsi"]))
                    summary["tier2"].append(vessel)
                    continue
                record, category = feature_to_record(feature, vessel, read_at, check_now)
                records.append(record)
                if category == "ok":
                    summary["ok"].append(record["mmsi"])
                else:
                    summary["stale" if category == "stale" else "errors"].append(record["mmsi"])
                    summary["tier2"].append(vessel)
    finally:
        client.close()
    return records, summary
