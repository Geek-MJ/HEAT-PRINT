"""Record and summarise real usability sessions. Standard library only. See docs/usability/README.md.

    python3 scripts/usability.py record
    python3 scripts/usability.py summary
"""
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
import csv, sys, time

FILE = Path(__file__).resolve().parents[1] / 'docs/usability/sessions.csv'
FIELDS = ['recorded_utc', 'person', 'experience', 'way', 'place', 'order', 'seconds', 'finished', 'correct_of_6', 'proof_question_correct', 'comment']
WAYS = {'A': 'separate sources', 'B': 'HEATPRINT'}


def ask(q, ok=lambda v: bool(v)):
    while True:
        v = input(q + ' ').strip()
        if ok(v):
            return v
        print('  Please answer in the form shown.')


def record():
    yes = lambda v: v.lower() in ('y', 'n')
    row = {'person': ask('Person code (P1, P2, not a name):', lambda v: v[:1].upper() == 'P' and v[1:].isdigit()).upper(), 'experience': ask('Experience with satellite data (none, some, professional):', lambda v: v in ('none', 'some', 'professional')),
           'way': ask('Way, A = separate sources, B = HEATPRINT:', lambda v: v.upper() in WAYS).upper(), 'place': ask('Place (coordinate or case id):'), 'order': ask('Is this their first or second round (1 or 2):', lambda v: v in ('1', '2'))}
    input('Press Enter when the person starts. ')
    t = time.monotonic()
    input('Press Enter when they finish or give up. ')
    row |= {'seconds': round(time.monotonic() - t), 'finished': ask('Did they finish? (y/n):', yes).lower(), 'correct_of_6': ask('Correct answers out of 6, against your key:', lambda v: v in list('0123456')),
            'proof_question_correct': ask('Did they say the evidence does not prove who caused it? (y/n):', yes).lower(), 'comment': input('Comment in their words (optional): ').strip(), 'recorded_utc': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    new = not FILE.exists()
    with FILE.open('a', newline='') as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    print(f"Saved: {row['seconds']} s, {row['correct_of_6']} of 6 correct.")


def summary():
    rows = list(csv.DictReader(FILE.open(newline=''))) if FILE.exists() else []
    if not rows:
        sys.exit('No sessions have been recorded, so there is nothing to report.')
    people = {r['person'] for r in rows}
    print(f'{len(people)} people, {len(rows)} rounds')
    for k, name in WAYS.items():
        x = [r for r in rows if r['way'] == k]
        if x:
            print(f"\n{k}, {name}: {len(x)} rounds, {sum(r['finished'] == 'y' for r in x)} finished, {sum(r['order'] == '1' for r in x)} went first")
            print('  seconds:', sorted(int(r['seconds']) for r in x), 'median', median(int(r['seconds']) for r in x))
            print('  correct of 6:', sorted(int(r['correct_of_6']) for r in x), 'median', median(int(r['correct_of_6']) for r in x))
    both = [p for p in sorted(people) if {r['way'] for r in rows if r['person'] == p} == set(WAYS)]
    for p in both:
        s = {r['way']: int(r['seconds']) for r in rows if r['person'] == p}
        print(f"  {p}: A {s['A']} s, B {s['B']} s")
    print('\nSmall sample, run by the team that built the tool. Report every value, the order, and unfinished rounds.')


if __name__ == '__main__':
    {'record': record, 'summary': summary}.get(sys.argv[1] if len(sys.argv) > 1 else '', lambda: sys.exit(__doc__))()
