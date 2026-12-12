"""Short eBay sold-search queries.

eBay only lists items whose titles contain every word of a search. Long searches
(model-year ranges, full model names, "OEM used", long catalog part names) usually
come back as "No exact matches found". These helpers keep each search to an OEM part
number, or a model plus the words sellers actually put in titles.
"""
import re

# Words sellers rarely put in titles, or that only narrow the search.
FILLER = {'OEM', 'USED', 'GENUINE', 'FACTORY', 'COMPLETE', 'ORIGINAL', 'ASSEMBLY', 'ASSY',
          'W/', 'WITH', 'AND', 'FOR', 'THE', 'PICKUP', 'TRUCK', 'SEDAN', 'COUPE', 'WAGON',
          'HATCHBACK', '2WD', '4WD', 'AWD', '4X4', '4X2', 'FWD', 'RWD'}
BODY = FILLER | {'VAN', 'SUV', 'CAB', 'CREW', 'EXTENDED', 'REGULAR', 'CONVERTIBLE'}
WEIGHT_CLASS = {'1500', '2500', '3500', 'HD'}
YEAR = re.compile(r'^(?:19|20)\d{2}(?:-(?:19|20)?\d{2})?$')
SHORT_RANGE = re.compile(r'^\d{2}-\d{2}$')
LEXUS_STYLE = re.compile(r'^([A-Z]{2,3}) (\d{3}[A-Z]{0,2})$')
MAX_WORDS = 6
MAX_NEGATIVES = 4

ENGINE_COMPUTER = {
    'FORD': 'PCM', 'LINCOLN': 'PCM', 'MERCURY': 'PCM', 'DODGE': 'PCM', 'CHRYSLER': 'PCM',
    'JEEP': 'PCM', 'RAM': 'PCM', 'BMW': 'DME', 'MINI': 'DME',
    'TOYOTA': 'ECU', 'LEXUS': 'ECU', 'SCION': 'ECU', 'HONDA': 'ECU', 'ACURA': 'ECU',
    'NISSAN': 'ECU', 'INFINITI': 'ECU', 'MAZDA': 'ECU', 'SUBARU': 'ECU', 'MITSUBISHI': 'ECU',
    'HYUNDAI': 'ECU', 'KIA': 'ECU', 'VOLKSWAGEN': 'ECU', 'AUDI': 'ECU', 'MERCEDES-BENZ': 'ECU',
}

# Catalog part id -> words sellers use in titles. No side, year or "OEM".
TERMS = {
    'transmission-control-module': 'TCM', 'body-control-module': 'BCM',
    'abs-hydraulic-actuator': 'ABS pump', 'abs-pump-motor': 'ABS pump',
    'electronic-power-steering-controller': 'power steering module',
    'parking-aid-module': 'parking aid module', 'door-control-module': 'door module',
    'headlamp-control-module': 'headlight module', 'gateway-module': 'gateway module',
    'transfer-case-control-module': 'transfer case module',
    'fuel-pump-driver-module': 'fuel pump module', 'glow-plug-control-module': 'glow plug module',
    'cruise-control-servo': 'cruise control', 'instrument-cluster': 'cluster',
    'radio-head-unit': 'radio', 'navigation-display': 'navigation', 'infotainment-control-module': 'radio module',
    'audio-amplifier': 'amplifier', 'front-door-speaker': 'door speaker', 'rear-speaker': 'speaker',
    'oem-subwoofer': 'subwoofer', 'cd-changer': 'CD changer', 'rear-entertainment-screen': 'DVD',
    'center-dash-clock': 'clock', 'usb-media-hub': 'USB', 'steering-wheel-audio-switch': 'steering wheel switch',
    'hands-free-microphone': 'microphone', 'left-headlamp': 'headlight', 'right-headlamp': 'headlight',
    'left-tail-lamp': 'tail light', 'right-tail-lamp': 'tail light', 'left-fog-lamp': 'fog light',
    'right-fog-lamp': 'fog light', 'third-brake-lamp': 'third brake light', 'license-plate-light': 'license plate light',
    'left-side-mirror': 'side mirror', 'right-side-mirror': 'side mirror', 'interior-rearview-mirror': 'rear view mirror',
    'mirror-adjustment-switch': 'mirror switch', 'forward-exterior-camera': 'front camera', 'rear-camera': 'backup camera',
    'parking-sensor': 'parking sensor', 'surround-view-camera-module': 'camera module',
    'overhead-console': 'overhead console', 'center-console': 'center console', 'center-console-lid': 'console lid',
    'center-console-cup-holder-insert': 'cup holder', 'dash-mounted-cup-holder': 'cup holder', 'dash-bezel': 'dash bezel',
    'instrument-cluster-hood': 'cluster bezel', 'glove-box-door': 'glove box', 'dash-air-vent': 'air vent',
    'interior-door-pull-handle': 'interior door handle', 'driver-front-door-panel': 'door panel',
    'passenger-front-door-panel': 'door panel', 'rear-door-panel': 'door panel', 'cargo-shade': 'cargo cover',
    'cargo-floor-panel': 'cargo floor', 'removable-rear-cargo-tray': 'cargo tray', 'left-sun-visor': 'sun visor',
    'right-sun-visor': 'sun visor', 'dome-lamp-assembly': 'dome light', 'a-pillar-finish-trim': 'pillar trim',
    'door-scuff-plate': 'sill plate', 'dashboard-ashtray': 'ashtray', 'driver-master-window-switch': 'window switch',
    'headlight-switch': 'headlight switch', 'hazard-switch': 'hazard switch', 'wiper-stalk-switch': 'wiper switch',
    'turn-signal-stalk': 'turn signal switch', 'power-seat-adjustment-switch': 'seat switch',
    'seat-heater-switch': 'heated seat switch', 'front-seat-headrest': 'headrest', 'rear-seat-headrest': 'headrest',
    'manual-seat-adjustment-handle': 'seat handle', 'seat-track-motor': 'seat motor',
    'pedal-adjustment-switch': 'pedal switch', 'trailer-brake-controller': 'trailer brake controller',
    'hvac-control-head': 'climate control', 'rear-hvac-controls': 'rear climate control', 'blower-motor': 'blower motor',
    'blower-resistor-or-control-module': 'blower resistor', 'blend-door-actuator': 'blend door actuator',
    'a-c-compressor': 'AC compressor', 'a-c-condenser': 'AC condenser', 'a-c-evaporator': 'evaporator',
    'cabin-temperature-sensor': 'temperature sensor', 'alternator': 'alternator', 'starter-motor': 'starter',
    'engine-intake-manifold': 'intake manifold', 'throttle-body': 'throttle body', 'mass-airflow-sensor': 'mass air flow',
    'map-sensor': 'MAP sensor', 'ignition-coil': 'ignition coil', 'ignition-coil-pack': 'coil pack',
    'distributor': 'distributor', 'idle-air-control-valve': 'idle air control', 'fuel-injector': 'fuel injector',
    'fuel-rail': 'fuel rail', 'vacuum-pump': 'vacuum pump', 'alternator-bracket': 'alternator bracket',
    'serpentine-tensioner': 'belt tensioner', 'radiator-fan-assembly': 'radiator fan', 'radiator-fan-motor': 'fan motor',
    'fan-shroud': 'fan shroud', 'radiator-overflow-tank': 'coolant reservoir', 'coolant-expansion-tank': 'coolant reservoir',
    'intercooler': 'intercooler', 'turbocharger': 'turbo', 'supercharger': 'supercharger', 'oil-cooler': 'oil cooler',
    'transmission-shifter': 'shifter', 'manual-shifter-assembly': 'shifter', 'transmission-selector-cable': 'shifter cable',
    'transfer-case-actuator': 'transfer case motor', 'front-axle-actuator': '4WD actuator',
    'rear-differential-cover': 'differential cover', 'power-steering-pump': 'power steering pump',
    'power-steering-reservoir': 'power steering reservoir', 'steering-shaft-coupler': 'steering shaft',
    'wheel-speed-sensor': 'wheel speed sensor', 'wheel-hub-assembly': 'wheel hub', 'oem-alloy-wheel': 'wheel',
    'oem-wheel-center-cap': 'center cap', 'spare-tire-carrier': 'spare tire carrier', 'hood': 'hood',
    'hood-latch': 'hood latch', 'hood-hinge': 'hood hinge', 'left-front-fender': 'fender', 'right-front-fender': 'fender',
    'front-grille': 'grille', 'fuel-door': 'fuel door', 'front-bumper-cover': 'front bumper',
    'rear-bumper-cover': 'rear bumper', 'front-door-shell-left': 'front door', 'front-door-shell-right': 'front door',
    'driver-front-window-regulator': 'window regulator', 'passenger-front-window-regulator': 'window regulator',
    'driver-front-window-motor': 'window motor', 'passenger-front-window-motor': 'window motor',
    'driver-front-door-latch': 'door latch', 'passenger-front-door-latch': 'door latch',
    'driver-front-door-glass': 'door glass', 'passenger-front-door-glass': 'door glass', 'rear-door-glass': 'door glass',
    'trunk-lid': 'trunk lid', 'liftgate-shell': 'liftgate', 'liftgate-motor': 'liftgate motor',
    'liftgate-latch-actuator': 'liftgate latch', 'rear-hatch-wiper-motor': 'rear wiper motor', 'tailgate-shell': 'tailgate',
    'tailgate-handle': 'tailgate handle', 'tailgate-hinge': 'tailgate hinge', 'bed-tie-down-cleat': 'tie down',
    'bed-rail-cap': 'bed rail cap', 'tonneau-cover': 'tonneau cover', 'roof-rack-crossbar': 'roof rack',
    'sunroof-switch': 'sunroof switch', 'sunroof-motor': 'sunroof motor', 'front-wiper-motor': 'wiper motor',
    'wiper-linkage-assembly': 'wiper linkage', 'washer-reservoir': 'washer reservoir', 'washer-fluid-pump': 'washer pump',
    'horn': 'horn', 'hybrid-battery-cooling-blower-standalone-low-voltage': 'battery cooling fan',
    'hybrid-cooling-duct-external-plastic': 'battery duct', 'hybrid-gauge-display-low-voltage': 'display',
    'hybrid-shift-selector-trim': 'shifter', 'ev-charge-port-door-body-panel-only': 'charge port door',
    'convertible-top-switch': 'convertible top switch', 'convertible-roof-latch': 'convertible latch',
}
SIDE = re.compile(r'\b(?:left|right|driver|passenger|lh|rh)\b|\([^)]*\)', re.I)
SIDE_WORDS = {'LEFT', 'RIGHT', 'DRIVER', 'PASSENGER', 'LH', 'RH'}
RENAME = {'HEADLAMP': 'headlight', 'TAILLAMP': 'taillight', 'LAMP': 'light'}
KEEP_UPPER = {'BMW', 'GMC'}

# Hand-tuned searches for curated rules whose own query is long or descriptive.
RULE_QUERIES = {
    'exc-mirror': 'Excursion auto dimming mirror', 'obs-cup': 'F150 cup holder', 'obs-bezel': 'F150 dash bezel',
    'srx-hid': 'SRX HID headlight', 'f150-pedal': 'F150 pedal adjust switch',
    'f150-brake': 'F150 trailer brake controller', 'honda-head': 'Odyssey DVD headphones',
    'lex-audio': 'GS300 amplifier', 'bmw-audio': 'BMW E90 amplifier', 'volvo-audio': 'Volvo premium amplifier',
    'jeep-bezel': 'Grand Cherokee dash bezel', 'gm-switch': 'Silverado window switch',
    'lex-gs-nav': 'Lexus GS350 navigation display', 'q50-adaptive-led': 'Q50 adaptive LED headlight',
    'q50-nav': 'Q50 upper navigation display', 'q50-camera-mirror': 'Q50 mirror camera', 'q50-tail': 'Q50 outer tail light',
    'gm-z71-cluster': 'Z71 carbon instrument cluster', 'gm-hd-mirror': 'Silverado HD towing mirror',
    'ford-tow-mirror': 'Super Duty telescoping tow mirror', 'ford-sync3': 'SYNC 3 APIM 8 inch',
    'gm-hmi': 'Silverado HMI module', 'bmw-cic': 'BMW E90 CIC navigation', 'bmw-idrive': 'BMW E90 iDrive controller',
    'honda-nav': 'Accord navigation display', 'cobra-m112': 'M112 supercharger -swap -kit -ported',
    'quick-gmt800-long-gray': 'Silverado overhead console gray -short -2pin -tan',
    'quick-ram-roof-sunroof': 'Ram overhead console sunroof -switch-only -lens',
    'quick-tacoma-gray-tray': 'Tacoma overhead console gray -repair',
    'quick-tundra-brown-roof': 'Tundra overhead console brown -gray -compass',
    'quick-4runner-radio-trim': '4Runner radio climate bezel -aftermarket -carbon',
    'quick-element-sc-floor': 'Element SC center console -EX -LX -cupholder -radio',
    'quick-element-handbrake': 'Element center console cup holder',
    'quick-odyssey-sunroof': 'Odyssey overhead console sunroof -switch-only',
    'quick-nissan-d40-sunroof': 'Frontier overhead console sunroof -switch-only',
    'quick-f150-filler-wood': 'F150 dash filler panel wood',
    'quick-350z-heat-switch': '350Z heated seat switch -harness -single',
    'quick-lc100-upper-wood': 'Land Cruiser upper dash wood trim -kit -aftermarket',
    'donor-high-shade-beige': 'Highlander cargo cover beige',
}


def _digits(token):
    return sum(ch.isdigit() for ch in token)


def _key(token):
    return re.sub(r'[^A-Z0-9]', '', token.upper())


def is_part_number(token):
    """OEM-style numbers have at least five digits; years and year ranges don't count."""
    token = token.strip(',;')
    if YEAR.match(token) or SHORT_RANGE.match(token):
        return False
    return (bool(re.fullmatch(r'[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*', token))
            and len(token) >= 6 and _digits(token) >= 5)


def _display(token):
    if token.upper() in KEEP_UPPER:
        return token.upper()
    return token.title() if token.isalpha() else token


def model_term(make, model):
    """'SILVERADO 1500 PICKUP' -> 'Silverado'; 'RX 400H' -> 'RX400H'; '3' -> 'Mazda 3'."""
    make = (make or '').strip().upper()
    model = re.sub(r'\s+', ' ', (model or '').strip().upper())
    joined = LEXUS_STYLE.match(model)
    if joined:
        model = joined[1] + joined[2]
    # Titles usually say F150 / E350 without the hyphen.
    model = re.sub(r'\b([FE])-(\d{3})\b', r'\1\2', model)
    tokens = [t for t in model.split(' ') if t and t not in BODY]
    if len(tokens) > 1:
        tokens = [t for t in tokens if t not in WEIGHT_CLASS] or tokens
    if not tokens:
        return _display(make) if make else ''
    first = tokens[0]
    needs_make = bool(make) and (len(first) <= 3 or first.isdigit() or first in ('SERIES', 'CLASS'))
    words = ([make] if needs_make else []) + tokens
    return ' '.join(_display(w) for w in words)


def part_term(part_id, name='', make=''):
    if part_id == 'engine-control-module':
        return ENGINE_COMPUTER.get((make or '').strip().upper(), 'ECM')
    if part_id in TERMS:
        return TERMS[part_id]
    cleaned = SIDE.sub(' ', name or '')
    words = [w for w in cleaned.split() if w.upper() not in FILLER]
    return ' '.join(words[:3]).lower()


def generic_query(make, model, part_id, name=''):
    lead = model_term(make, model)
    term = part_term(part_id, name, make)
    return ' '.join(x for x in (lead, term) if x)


def simplify(query, models=()):
    """Trim a hand-written search to words likely in a title. Idempotent."""
    tokens = [t for t in str(query or '').split() if not re.search(r'[{}*()]', t)]
    negatives = [t for t in tokens if t.startswith('-') and len(t) > 1][:MAX_NEGATIVES]
    words = [t for t in tokens if not t.startswith('-')]
    numbers = [t.strip(',;') for t in words if is_part_number(t)]
    if numbers:
        return ' '.join([numbers[0]] + negatives)
    # Rules list sister models (Silverado|Sierra). eBay needs every word, so keep only
    # the words of the first alternative that appears in the query.
    alternatives = [{_key(w) for w in str(m).split()} for m in models if str(m).strip()]
    chosen = None
    out, seen = [], set()
    for token in words:
        upper = token.upper().strip(',;')
        key = _key(upper)
        if (not key or YEAR.match(upper) or SHORT_RANGE.match(upper) or upper in FILLER
                or upper in SIDE_WORDS or key in seen):
            continue
        owners = [i for i, alt in enumerate(alternatives) if key in alt]
        if owners:
            if chosen is None:
                chosen = owners[0]
            elif chosen not in owners:
                continue
        seen.add(key)
        out.append(RENAME.get(upper, token))
    return ' '.join(out[:MAX_WORDS] + negatives)


def fill_template(query, make='', model=''):
    """Substitute {year}/{make}/{model} the way titles read: no year, short model name."""
    query = str(query or '').replace('{year}', ' ')
    query = query.replace('{make} {model}', model_term(make, model) or '')
    query = query.replace('{model}', model_term('', model) or '')
    return query.replace('{make}', _display((make or '').upper()) if make else '')


def rule_query(rule, make='', model=''):
    """Search for a curated rule: a tuned query, its single OEM number, or a trimmed query."""
    explicit = rule.get('sold_query') or RULE_QUERIES.get(rule.get('id'))
    if explicit:
        return explicit
    numbers = [n for n in rule.get('part_numbers') or [] if is_part_number(n.replace(' ', ''))]
    negatives = [t for t in str(rule.get('query', '')).split() if t.startswith('-') and len(t) > 1][:MAX_NEGATIVES]
    if len(numbers) == 1:
        return ' '.join([numbers[0]] + negatives)
    query = fill_template(rule.get('query', ''), make, model)
    return simplify(query, str(rule.get('model', '')).split('|'))
