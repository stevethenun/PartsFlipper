"""Researched eBay sold prices for any part, published as market_sales.csv on the sold-data branch.

Columns (header row required; extra columns are ignored):
  part_number  exact OEM number printed on the part (optional)
  make, model, year  a vehicle the sale fits; used for the model-generation ballpark
  part_type    a master_parts.json id such as overhead-console or abs-hydraulic-actuator
  sold_date    YYYY-MM-DD the listing sold
  price        final item price in US dollars, shipping excluded
  status       displayed (the sold price eBay shows) or confirmed (actual accepted price)
  url          https://www.ebay.com/itm/<item number> for that sold listing
  title, condition, notes  optional

A row with a part number feeds that exact OEM family (counted like any other sale).
A row with make, model, year and part_type also feeds the generation ballpark for that
part type, which ranks cars but never counts toward verified profit.
"""
import csv
import io
import json
from datetime import date
from pathlib import Path

import model_generations
from vehicle_first import oem_number

ROOT = Path(__file__).resolve().parent
PART_IDS = frozenset(p['id'] for p in json.loads((ROOT / 'master_parts.json').read_text(encoding='utf-8')))
MAX_ROWS = 25000
MAX_SALES_PER_KEY = 60
MAX_AGE_DAYS = 365
UNSHARED_MODELS = ('', 'UNKNOWN', 'LINCOL', 'PARTS CAR', 'OTHER')


def generation_key(make, model, year, part_type):
    """The ballpark key the trip view uses for this make/model/year and part type."""
    if part_type not in PART_IDS:
        return ''
    try:
        year = int(str(year).strip())
    except (TypeError, ValueError):
        return ''
    if not 1950 <= year <= date.today().year + 1:
        return ''
    mk, md = model_generations.identity({'year': year, 'make': str(make or ''), 'model': str(model or '')}, None)
    if not mk or md in UNSHARED_MODELS or md == mk:
        return ''
    generation, _years = model_generations.generation(year, mk, md)
    return 'ballpark:research:' + ':'.join((mk, md, generation)) + ':' + part_type


def parse(text, today, item_id):
    """Return {'market': {key: {'sales': [...], 'checked': iso}}, 'accepted': n, 'rejected': n}."""
    reader = csv.DictReader(io.StringIO(str(text or '').lstrip('﻿')))
    fields = {f.strip() for f in reader.fieldnames or []}
    if not {'sold_date', 'price', 'url'} <= fields:
        raise ValueError('market_sales.csv needs sold_date, price and url columns')
    market, accepted, rejected = {}, 0, 0
    for n, raw in enumerate(reader):
        if n >= MAX_ROWS:
            rejected += 1
            continue
        row = {str(k or '').strip(): str(v or '').strip() for k, v in raw.items()}
        item = item_id(row.get('url'))
        try:
            sold = date.fromisoformat(row.get('sold_date', ''))
            price = round(float(row.get('price', '').replace('$', '').replace(',', '')), 2)
        except ValueError:
            rejected += 1
            continue
        status = (row.get('status') or 'displayed').lower()
        if (not item or status not in ('displayed', 'confirmed') or not 0 < price <= 100000
                or not 0 <= (today - sold).days <= MAX_AGE_DAYS):
            rejected += 1
            continue
        keys = []
        sku = oem_number(row.get('part_number', ''))
        if sku:
            keys.append('oem:' + sku)
        generation = generation_key(row.get('make'), row.get('model'), row.get('year'), row.get('part_type'))
        if generation:
            keys.append(generation)
        if not keys:
            rejected += 1
            continue
        detail = ' · '.join(x for x in (row.get('title', ''), row.get('condition', ''), row.get('notes', '')) if x)
        sale = {'sold_date': sold.isoformat(), 'price': price, 'status': status,
                'url': 'https://www.ebay.com/itm/' + item, 'notes': detail[:300], 'entry_source': 'market_feed'}
        for key in keys:
            entry = market.setdefault(key, {'sales': {}, 'checked': today.isoformat()})
            old = entry['sales'].get(item)
            if old is None or (status == 'confirmed' and old['status'] != 'confirmed'):
                entry['sales'][item] = sale
        accepted += 1
    for entry in market.values():
        entry['sales'] = sorted(entry['sales'].values(), key=lambda c: c['sold_date'], reverse=True)[:MAX_SALES_PER_KEY]
    return {'market': market, 'accepted': accepted, 'rejected': rejected}
