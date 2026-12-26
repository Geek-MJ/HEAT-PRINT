"""One evidence report, composed from the active case. The page, the PDF and the Markdown share this source."""
from datetime import datetime, timezone
from pathlib import Path

from .brief import brief, day, dist, mw, ratio

PRIORITY = {'review_first': 'Investigate first', 'watch': 'Watch', 'routine_observed': 'Routine', 'insufficient_history': 'Insufficient history'}
MODEL = {'regional_v2_noaa': 'Regional V2, NOAA-only variant', 'regional_v2_aux': 'Regional V2, with recent Suomi NPP', 'permian_catboost_v1': 'Permian CatBoost V1', 'global_v1': 'Global ranker V1', 'unavailable': 'No model score'}
NONE_UP, NONE_DOWN = 'No indicator currently supports further investigation.', 'No case-specific caution is recorded. The general limitations below apply.'


def coord(lat, lon):
    return f"{abs(lat):.5f}° {'N' if lat >= 0 else 'S'}, {abs(lon):.5f}° {'E' if lon >= 0 else 'W'}"


def scene(l):
    """The exact pass when it was recorded, otherwise the days that were searched."""
    return f"acquired {day(l['acquired_utc'])}, {l['acquired_utc'][11:16]} UTC" if l.get('acquired_utc') else f"most recent image between {day(l['window'][0])} and {day(l['window'][1])}, exact date not recorded"


def summary(c):
    """What was measured, in sentences built only from this case's own values."""
    n, p, r = c['today_pixel_count'], c['today_approx_pass_count'], ratio(c)
    out = [f"On {day(c['observation_date'])} (UTC), VIIRS recorded {n} thermal pixel{'s' if n != 1 else ''} in this 1 km grid cell in about {p} satellite pass{'es' if p != 1 else ''}, with a median fire radiative power of {mw(c['latest_observed_mw'])}."]
    out.append(f"This is {r:.2f} times the median of the {min(7, c['prior_observation_days'])} previous observed days ({mw(c['prior_7_observed_median_mw'])})." if r else 'There are too few earlier observed days for a comparison.')
    return out + [f"Heat was detected on {c['recent_distinct_observed_days']} of the last 30 days. The other days are unknown, not zero."]


def compose(c, snapshot, tested=None):
    b, f, cat, fld, layers = brief(c), c['forecast'], c['any_historical_catalog'], c['nearest_field'], c['context'].get('layers') or {}
    m, swir, r = b['model'], c['context'].get('swir_check'), ratio(c)
    first, last = (c['timeline'][0]['date'], c['timeline'][-1]['date']) if c['timeline'] else (None, None)
    top = tested and tested['ranking']['model']
    rows = [] if f['value_mw'] is None else [
        ['Model rank', f"{m['rank']} of {m['of']} eligible cells in this region and sensor family"], ['Expected power if detected', f"{mw(f['value_mw'])}, nominal {round((f['historical_interval_nominal'] or 0) * 100)}% interval {mw(f['interval_low_mw'])} to {mw(f['interval_high_mw'])}"],
        ['Interval coverage in the Permian test', 'not measured for this region' if f['pilot_holdout_empirical_coverage'] is None else f"{f['pilot_holdout_empirical_coverage'] * 100:.1f}%"]]
    return {
        'case_id': c['case_id'], 'title': c['place_name'], 'cell_id': c['cell_id'], 'snapshot_id': snapshot.id, 'composed_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'latitude': c['latitude'], 'longitude': c['longitude'], 'observation_date': c['observation_date'], 'priority': c['priority'], 'priority_label': PRIORITY[c['priority']], 'queue_rank': c['queue_rank'], 'queue_total': len(snapshot.leads),
        'brief': b, 'summary': summary(c), 'next_step': c['next_step'],
        'headline': [['Compared with usual', 'Not available' if r is None else f'{r:.1f} times', f"{mw(c['latest_observed_mw'])} on {day(c['observation_date'], False)}. Earlier median {mw(c['prior_7_observed_median_mw'])}"],
                     ['Days detected', f"{c['recent_distinct_observed_days']} of 30", 'Other days are unknown, not zero'],
                     ['Model rank', 'Not available' if m['rank'] is None else f"{m['rank']} of {m['of']}", f"{'Historical forecast' if m['passed'] else 'Forecast'} for {day(f['target_date'], False)}, if detected again" if m['rank'] else 'Fewer than five earlier observed days']],
        'pictures': [{'url': f"/api/cases/{c['case_id']}/context/{k}?v={snapshot.id}", 'layer': k, 'label': layers[k]['label'], 'caption': f"Sentinel-2, {scene(layers[k])}. {layers[k]['bands']}. About 7 km across. Detection date {day(c['observation_date'])}."} for k in ('s2_natural', 's2_swir') if k in layers],
        'model_limits': ['The model ranks locations by the chance of elevated heat the next day. It does not detect flaring, emissions or violations.', 'It applies only if heat is detected on the target date. It does not predict whether a detection will occur.',
                         *([f"In a retrospective test on {len(tested['cohort']['regions'])} regions it was not trained on, {top['elevated_in_top_tenth']} of its {top['selected']} highest-ranked observations ({top['rate'] * 100:.1f}%) were elevated the next day, against {tested['cohort']['base_rate'] * 100:.1f}% overall. Most were not."] if top and c['risk_model_version'] == 'regional_v2_noaa' else [])] if m['rank'] else [m['text']],
        'location': [['Cell centre', coord(c['latitude'], c['longitude'])], ['Country', c['in_country'] or 'Not available'], ['Monitored area', f"{c['region_label']}, a fixed rectangle that can cross borders"], *([['Nearest town on the map', f"{c['near_place']['name']}, {c['near_place']['country']}, {c['near_place']['distance_km']:.1f} km"]] if c.get('near_place') else []), ['Grid cell', f"{c['cell_id']}, 1 km. The centre is not a facility location."], ['Observation date', c['observation_date'] + ' (UTC)'],
                     ['Observations retrieved', (snapshot.retrieval['retrieved_utc'] or 'not available')[:16].replace('T', ' ') + (' UTC' if snapshot.retrieval['retrieved_utc'] else '')],
                     ['Evidence generated', c['generated_utc'][:16].replace('T', ' ') + ' UTC'], ['Sensor family', c['source_family']]],
        'observations': [['Latest observed median', mw(c['latest_observed_mw'])], ['Median of the 7 earlier observed days', mw(c['prior_7_observed_median_mw'])], ['Highest earlier observed day', mw(c['historical_max_mw'])],
                         ['Thermal pixels on the observation date', str(c['today_pixel_count'])], ['Approximate satellite passes on the observation date', str(c['today_approx_pass_count'])],
                         ['Observation record in this dataset', f'{first} to {last}, {len(c["timeline"])} observed days' if first else 'not available']],
        'context': [['Nearest catalogued flare', f"{dist(cat['distance_m'])} from the closest recent thermal pixel ({cat['pixel_observed_utc'][:16].replace('T', ' ')} UTC), catalogue year {cat['year']}"],
                    ['Nearest registered field centroid', f"{fld['name']}, {fld['distance_km']:.2f} km from the cell centre. Location accuracy: {fld['location_accuracy']}."]],
        'pixels': c['latest_pixels'],
        'forecast': {'available': bool(rows), 'rows': rows, 'target_date': f['target_date'], 'model': f['model'], 'model_version': MODEL.get(c['risk_model_version'], c['risk_model_version']), 'condition': f['condition'],
                     'timing': f"Observation date {day(c['observation_date'])}, target date {day(f['target_date'])}. Generated {c['forecast_timing']}."},
        'imagery_check': None if not swir else {'found': swir['clusters_near_cell'], 'meaning': swir['meaning'], 'rule': swir['rule'], 'scene': scene(layers['s2_swir'])},
        'limits': c['limits'],
        'sources': ['NASA FIRMS, VIIRS 375 m active fire detections', 'World Bank Global Flaring and Methane Reduction, annual flare estimates, 2012–2025', 'Global Energy Monitor, Global Oil and Gas Extraction Tracker, field centroids (CC BY 4.0)'] +
                   (['Contains modified Copernicus Sentinel data 2026'] if layers else []),
    }


def _model_lines(r):
    m = r['brief']['model']
    return [('Historical forecast. ' if m['passed'] and m['rank'] else '') + m['text'], *([m['outcome']] if m['outcome'] else ['The outcome for this date has not been checked.'] if m['passed'] and m['rank'] else [])]


def markdown(r):
    b, table = r['brief'], lambda rows: ['| | |', '|---|---|', *[f'| {k} | {v} |' for k, v in rows], '']
    items = lambda xs, none='': ([f"- {x['text']} *({x['source']})*" for x in xs] or [none]) + ['']
    plain = lambda xs: [*[f'- {x}' for x in xs], '']
    out = [f"# HEATPRINT evidence report: {r['title']}, cell {r['cell_id']}", '', f"{coord(r['latitude'], r['longitude'])} · observed {day(r['observation_date'])}", '', f"Case `{r['case_id']}` · dataset `{r['snapshot_id']}` · generated {r['composed_utc']}", '',
           '## Why it stands out', '', f"**{b['headline']}.** {b['because']}", '', ' '.join(r['summary']), '', f"Priority: **{r['priority_label']}**, position {r['queue_rank']} of {r['queue_total']}. Priorities are set by fixed rules, not by the model alone.", '',
           '| Measurement | Value | Note |', '|---|---|---|', *[f'| {a} | {v} | {n} |' for a, v, n in r['headline']], '',
           '## What the model indicates', '', *[f'{t}\n' for t in _model_lines(r)], '## Supports follow-up', '', *items(b['supports'], NONE_UP), '## Reasons for caution', '', *items(b['cautions'], NONE_DOWN), '## Not known', '', *items(b['unknown']),
           '## What to do next', '', r['next_step'], '', '## Model limitations', '', *plain(r['model_limits']),
           '## Location and dates', '', *table(r['location']), '## Observations', '', *table(r['observations']), '## Nearby records', '', *table(r['context']), 'Proximity to a record does not identify the source.', '']
    if r['pixels']:
        out += ['## Thermal pixels on the observation date', '', '| Time (UTC) | Satellite | FRP | Confidence | Position |', '|---|---|---|---|---|',
                *[f"| {p['observed_utc'][:16].replace('T', ' ')} | {p['satellite']} | {mw(p['frp_mw'])} | {p['confidence']} | {coord(p['latitude'], p['longitude'])} |" for p in r['pixels']], '', *sorted({f"Source: {p['source']}" for p in r['pixels']}), '']
    f, i = r['forecast'], r['imagery_check']
    out += ['## Conditional forecast', '', *([*table([*f['rows'], ['Power estimate', f['model']], ['Ranking model', f['model_version']]]), f['timing'], '', f['condition'], ''] if f['available'] else ['No forecast is available. The location has fewer than five earlier observed days.', ''])]
    out += ['## Satellite imagery', '', *([f"- {p['label']}: {p['caption']}" for p in r['pictures']] or ['Not available. No dated imagery is stored for this location.']), '']
    if i:
        out += [i['rule'], '', i['meaning'], '']
    return '\n'.join([*out, '## General limitations', '', *plain(r['limits']), '## Data sources', '', *plain(r['sources'])]).rstrip() + '\n'


# --- PDF ------------------------------------------------------------------------------------------------------------
FONTS, INK, HEAT, SUN, TEAL, MUTE = Path(__file__).parent / 'fonts', (20, 21, 27), (244, 81, 44), (255, 212, 61), (8, 123, 121), (95, 91, 82)


def pdf(r, picture=lambda layer: None):
    """Two pages: the brief first, then the records behind it. Fonts and pictures are local files."""
    from fpdf import FPDF

    class Doc(FPDF):
        def footer(self):
            self.set_y(-12); self.set_font('S', '', 7.5); self.set_text_color(*MUTE)
            self.cell(0, 4, f"HEATPRINT · {r['case_id']} · dataset {r['snapshot_id']} · generated {r['composed_utc'][:16].replace('T', ' ')} UTC"); self.set_x(-30); self.cell(18, 4, f'{self.page_no()} / {{nb}}', align='R')
    d = Doc(format='A4'); d.set_margins(16, 14, 16); d.set_auto_page_break(True, 16); d.set_title(f"HEATPRINT evidence report {r['case_id']}"); d.set_author('HEATPRINT')
    d.add_font('H', '', FONTS / 'Anton-Regular.ttf'); d.add_font('S', '', FONTS / 'SourceSans3-Regular.ttf'); d.add_font('S', 'B', FONTS / 'SourceSans3-Bold.ttf')
    d.add_page(); W, X, b = d.epw, d.l_margin, r['brief']

    def say(t, size=9.6, style='', color=INK, w=0, h=None, gap=0):
        d.set_font('S', style, size); d.set_text_color(*color); d.multi_cell(w, h or size * .46, t, new_x='LEFT', new_y='NEXT', align='L'); d.set_y(d.get_y() + gap)

    def head(t, size=14, gap=1.2, before=4):
        if d.get_y() > 262:
            d.add_page()
        d.set_y(d.get_y() + before); d.set_x(X); d.set_font('H', '', size); d.set_text_color(*INK); d.multi_cell(0, size * .47, t, new_x='LMARGIN', new_y='NEXT', align='L'); d.set_y(d.get_y() + gap)

    def rows(xs):
        for k, v in xs:
            y = d.get_y()
            if y > 270:
                d.add_page(); y = d.get_y()
            d.set_draw_color(200, 195, 183); d.line(X, y, X + W, y); d.set_xy(X, y + .8); say(k, 8.6, 'B', w=62); low = d.get_y(); d.set_xy(X + 64, y + .8); say(v, 8.6, w=W - 64); d.set_xy(X, max(low, d.get_y()) + .8)

    def column(x, w, title, xs, none, color):
        d.set_xy(x, top); d.set_fill_color(*color); d.rect(x, top, w, 1.4, 'F'); d.set_xy(x, top + 3); d.set_font('H', '', 12.5); d.set_text_color(*INK); d.cell(w, 5, title); d.set_xy(x, top + 9.5)
        for e in xs or [{'text': none, 'source': ''}]:
            d.set_x(x); say(e['text'], 9, w=w)
            if e['source']:
                d.set_x(x); say(e['source'], 7.4, color=MUTE, w=w, gap=1.6)
        return d.get_y()
    d.set_font('H', '', 13); d.set_text_color(*INK); d.cell(30, 6, 'HEATPRINT'); d.set_font('S', '', 9.5); d.cell(0, 6.6, 'Evidence report', new_x='LMARGIN', new_y='NEXT'); d.set_fill_color(*HEAT); d.rect(X, d.get_y() + .5, 23, 1.1, 'F')
    head(r['title'], 24, 1, 4); say(f"{coord(r['latitude'], r['longitude'])}   ·   Observed {day(r['observation_date'])}   ·   {r['priority_label']}, position {r['queue_rank']} of {r['queue_total']}", 9.6, 'B', gap=1)
    head(b['headline'], 16, 1, 3); say(b['because'], 10, gap=2.5)
    y = d.get_y(); d.set_draw_color(*INK); d.set_line_width(.5); d.line(X, y, X + W, y); low = y
    for i, (k, v, n) in enumerate(r['headline']):
        x = X + i * W / 3; d.set_xy(x, y + 1.5); say(k, 8.6, 'B', w=W / 3 - 4); d.set_x(x); d.set_font('H', '', 19); d.cell(W / 3 - 4, 9.4, v, new_x='LEFT', new_y='NEXT'); say(n, 8.2, color=MUTE, w=W / 3 - 4); low = max(low, d.get_y())
    d.line(X, low + 1.5, X + W, low + 1.5); d.set_line_width(.2); d.set_xy(X, low + 2)
    head('What the model indicates', 12.5, .8, 1.5); say(' '.join(_model_lines(r)), 9.6)
    shots = [(p, picture(p['layer'])) for p in r['pictures']]; shots = [(p, f) for p, f in shots if f]
    if shots:
        y, w = d.get_y() + 3, (W - 5) / 2; h = 0
        for i, (p, f) in enumerate(shots):
            from PIL import Image
            im = Image.open(f).convert('RGB'); s = im.width; ih = int(s * .46); im = im.crop((0, (im.height - ih) // 2, s, (im.height - ih) // 2 + ih))
            d.image(im, X + i * (w + 5), y, w); hh = w * ih / s; d.set_draw_color(*INK); d.rect(X + i * (w + 5), y, w, hh); d.set_xy(X + i * (w + 5), y + hh + .8); say(f"{p['label']}. {p['caption']}", 7.4, color=MUTE, w=w); h = max(h, d.get_y())
        d.set_xy(X, h)
    top, w = d.get_y() + 4, (W - 8) / 2
    if top > 215:
        d.add_page(); top = d.get_y()
    a = column(X, w, 'Supports follow-up', b['supports'], NONE_UP, TEAL); page = d.page
    if page == 1 or d.get_y() >= top:
        low = column(X + w + 8, w, 'Reasons for caution', b['cautions'], NONE_DOWN, SUN)
    d.set_xy(X, max(a, low) + 3)
    if d.get_y() > 266:
        d.add_page()
    y = d.get_y(); d.set_fill_color(*SUN); d.rect(X, y, W, 13, 'F'); d.set_xy(X + 4, y + 1.8); say('What to do next', 8.6, 'B', w=W - 8); d.set_x(X + 4); say(r['next_step'], 10, w=W - 8); d.set_y(y + 14)
    if d.get_y() > 235:
        d.add_page()
    head('Not known'); [(d.set_x(X), say(f"–  {e['text']}", 9, gap=.6)) for e in b['unknown']]
    head('Records behind this report', 18, 1, 4); head('Location and dates', 12, 1, 0); rows(r['location']); head('Observations', 12, 1); rows(r['observations']); head('Nearby records', 12, 1); rows([*r['context'], ['Note', 'Proximity to a record does not identify the source.']])
    if r['forecast']['available']:
        head('Conditional forecast', 12, 1); rows([*r['forecast']['rows'], ['Power estimate', r['forecast']['model']], ['Ranking model', r['forecast']['model_version']], ['Dates', r['forecast']['timing']]])
    if r['pixels']:
        head('Thermal pixels on the observation date', 12, 1); rows([[f"{p['observed_utc'][11:16]} UTC, {p['satellite']}", f"{mw(p['frp_mw'])}, {p['confidence']} confidence, {coord(p['latitude'], p['longitude'])}"] for p in r['pixels']])
    head('Limitations', 12, 1); [(d.set_x(X), say(f'–  {t}', 8.6, gap=.4)) for t in [*r['model_limits'], *r['limits']]]
    head('Data sources', 12, 1); [(d.set_x(X), say(f'–  {t}', 8.6, gap=.4)) for t in r['sources']]
    return bytes(d.output())
