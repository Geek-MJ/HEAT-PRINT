import { useEffect, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Replay } from '../components/Replay'
import { Failed, Facts, Loading, Note } from '../components/ui'
import { useApi, useLeads, useStatus } from '../lib/api'
import type { CaseFile, Evaluation, Lead, Method, Ranking } from '../lib/types'
import { MODEL, clock, day, mw, n2, pct, placeName, plural, utc } from '../lib/format'

interface M { top_k: number; hits: number; precision: number; auroc: number }
interface Cohort { samples: number; positives: number; prevalence: number; methods: Record<string, M>; precision_difference_vs_prior_ratio_date_bootstrap_95pct: [number, number] }
interface V { n: number; positive: number; prevalence: number; always_normal: number; auroc: number; top_k: number; top_hits: number; top_precision: number; accuracy: { accuracy: number; tp: number; fp: number; fn: number }; daily_queue: { nominated: number; observed: number; unobserved: number; verified_hits: number; precision_among_observed: number } }
interface Bench {
  ranking: Ranking | null; export: { pilot_risk: Cohort; geographic_risk: Record<string, Cohort>; pilot_forecast: { samples: number; cells: number; target: [string, string]; selected_mae_mw: number; baseline_mae_mw: number; relative_mae_reduction: number; date_block_bootstrap_95pct_ci_mw: [number, number]; final_empirical_coverage: number }
    regional_v2: { combined_sensors_10_regions: { models: { v1: V; v2: V } }; noaa_only_6_regions: V; scope: string }; anomaly_validation: string }
}
const NAMES: Record<string, string> = { learned_ranker: 'Predictive model', ratio_prior_reference: 'Historical ratio (previous 7 observed days)', ratio_rolling_reference: 'Historical ratio (rolling median)', absolute_rise: 'Largest increase in MW', previous_elevated_frequency: 'Most frequent earlier elevated days' }
const PLACE: Record<string, string> = { neuquen: 'Argentina', libya: 'Libya', saudi_east: 'Saudi Arabia, east' }
const ROUTES: [string, string, string, string][] = [
  ['Permian, NOAA-20 and NOAA-21', 'permian_catboost_v1', 'TCN-attention and XGBoost blend', 'At least 5 earlier observed days'],
  ['Nine other regions, NOAA-20 and NOAA-21', 'regional_v2_noaa', 'Rolling median', 'At least 5 earlier days, no Suomi NPP detection in the last 7 days'],
  ['Nine other regions, with recent Suomi NPP', 'regional_v2_aux', 'Rolling median', 'At least 5 earlier days, Suomi NPP detected in the last 7 days'],
  ['Any region, Suomi NPP alone', 'global_v1', 'Rolling median', 'At least 5 earlier observed days'],
  ['Any region, short history', 'unavailable', 'None', 'Fewer than 5 earlier observed days'],
]

/** Links written before the sections were grouped still open the right group. */
const HOME: Record<string, string> = { regional: 'benchmarks', pilot: 'benchmarks', baselines: 'benchmarks', calibration: 'reliability', leakage: 'reliability', dataset: 'sources' }

/** A labelled section that opens on demand. Links to it open it. */
function Fold({ id, title, hint, children }: { id?: string; title: string; hint: string; children: ReactNode }) {
  const [seen, setSeen] = useState(false)
  return <details className="fold" id={id} onToggle={(e) => { if (e.currentTarget.open) setSeen(true) }}><summary><h3>{title}</h3><span>{hint}</span></summary>{seen && <div>{children}</div>}</details>
}

export default function HowItWorks() {
  const { data: b, error, retry } = useApi<Bench>('/api/benchmark'), { data: e } = useApi<Evaluation>('/api/evaluation'), { data: s } = useStatus(), { data: q } = useLeads(), { hash } = useLocation(), ready = !!(b && s && e)
  useEffect(() => {
    if (!ready || !hash) return
    const id = hash.slice(1), box = document.getElementById(HOME[id] ?? id); if (!box) return
    if (box instanceof HTMLDetailsElement) box.open = true
    // A section draws its content when it opens, so an older link to a part of it is resolved a moment later.
    const t = setTimeout(() => (document.getElementById(id) ?? box).scrollIntoView(), 80); return () => clearTimeout(t)
  }, [ready, hash])
  if (error) return <main id="main" className="page"><Failed error={error} retry={retry} what="The evaluation" /></main>
  if (!b || !s || !e) return <main id="main" className="page"><Loading what="evaluation" /></main>
  const p = b.export.pilot_risk, f = b.export.pilot_forecast, r = b.export.regional_v2, v2 = r.combined_sensors_10_regions.models.v2, no = r.noaa_only_6_regions, model = p.methods.learned_ranker, rule = p.methods.ratio_prior_reference, best = Math.max(...Object.entries(p.methods).filter(([k]) => k !== 'learned_ranker').map(([, m]) => m.hits)), ci = p.precision_difference_vs_prior_ratio_date_bootstrap_95pct, withPictures = q?.leads.filter((l) => l.has_context).length ?? 0
  return (
    <main id="main" className="page method">
      <header className="method-head"><h1>How HEATPRINT works</h1><p className="lede">Satellites record heat every day, but not what causes it. HEATPRINT answers a narrower question: which of these places should someone look at first, and why?</p></header>
      <ol className="flow">
        <li className="s-heat"><span>Statistics</span><h2>Detect</h2><p>Compares the latest heat at each 1 km location with the median of its seven earlier observed days.</p><p><b>Asks</b> Is this unusual here?</p></li>
        <li className="s-fc"><span>Trained model</span><h2>Forecast</h2><p>Ranks locations by the chance of elevated heat the next day, if heat is detected again.</p><p><b>Asks</b> Is it likely to be elevated tomorrow?</p></li>
        <li className="s-inv"><span>Fixed rules</span><h2>Investigate</h2><p>Sets the priority from the increase, its persistence, nearby catalogued flares and the model rank.</p><p><b>Asks</b> Which should be checked first?</p></li>
      </ol>

      <section className="band" id="evidence"><h2>How well does the model rank?</h2><Headline e={e} />{q && <Example leads={q.leads} />}</section>

      <section className="band" id="limitations"><h2>What HEATPRINT cannot tell you</h2><ul className="plain"><li><b>What the heat is.</b> It does not identify a source or show wrongdoing.</li><li><b>How much gas is burned.</b> Fire radiative power, in MW, is not a gas volume or an emission rate.</li><li><b>That a quiet place is quiet.</b> No detection means unknown, not zero.</li><li><b>That its priorities lead to better investigations.</b> They have not been checked against real outcomes.</li></ul></section>

      <section className="band folds"><h2>Technical details</h2>
        <Fold id="benchmarks" title="Complete benchmarks" hint="Every baseline, 95% intervals, results by region and the Permian pilot"><h3>Six regions excluded from training</h3><Test e={e} />
          {b.ranking && <><h3 id="regional">Results by region</h3><CompareDetail r={b.ranking} /></>}
          <h3 id="pilot">Permian pilot</h3><p>The Permian models were tested on dates later than their training period. These results are separate from the regional comparison above.</p>
        <div className="method-metrics">
          <div className="metric-hot"><span>Precision among the highest-ranked 10%</span><strong>{pct(model.precision, 1)}</strong><p>{model.hits} of {model.top_k} selections showed elevated activity. The best simple rule identified {best}. The difference is not statistically conclusive.</p></div>
          <div className="metric-sun"><span>Reduction in thermal power forecast error</span><strong>{pct(f.relative_mae_reduction, 1)}</strong><p>lower mean absolute error than a rolling historical median.</p></div>
        </div>
          <h3 id="baselines">All tests, including those where a simple rule did best</h3><p>Elevated activity means a next-day median at least twice that of the previous seven observed days and at least 1 MW higher. Each test includes only locations detected again the next day. AUROC is the probability that a randomly chosen elevated case ranks above a randomly chosen non-elevated case: 0.5 corresponds to chance and 1 to perfect ranking.</p>
        <div className="tablewrap"><table><thead><tr><th>Risk model and test</th><th>Next-day pairs</th><th>Elevated</th><th>AUROC</th><th>Precision among the top 10%</th><th>Share elevated overall</th></tr></thead><tbody>
          <tr><th scope="row">Permian CatBoost V1<small>Permian, later dates</small></th><td>{p.samples.toLocaleString('en')}</td><td>{p.positives}</td><td>{model.auroc.toFixed(3)}</td><td>{pct(model.precision, 1)} ({model.hits} of {model.top_k})</td><td>{pct(p.prevalence, 1)}</td></tr>
          <tr><th scope="row">Regional V2, NOAA-only<small>six regions excluded from training</small></th><td>{no.n.toLocaleString('en')}</td><td>{no.positive}</td><td>{no.auroc.toFixed(3)}</td><td>{pct(no.top_precision, 1)} ({no.top_hits} of {no.top_k})</td><td>{pct(no.prevalence, 1)}</td></tr>
          <tr><th scope="row">Regional V2<small>ten regions, all sensors</small></th><td>{v2.n.toLocaleString('en')}</td><td>{v2.positive.toLocaleString('en')}</td><td>{v2.auroc.toFixed(3)}</td><td>{pct(v2.top_precision, 1)} ({v2.top_hits.toLocaleString('en')} of {v2.top_k.toLocaleString('en')})</td><td>{pct(v2.prevalence, 1)}</td></tr></tbody></table></div>
        <h3>Permian baseline comparison</h3>
        <Bars rows={Object.entries(p.methods).map(([k, m]) => ({ k, label: NAMES[k] ?? k, v: m.precision, note: `${m.hits} of ${m.top_k}` }))} base={p.prevalence} />
        <p><b>The model's advantage in the Permian is not conclusive.</b> It identified {model.hits} elevated cases, compared with {best} for the best simple rule. Against the historical ratio ({rule.hits}), the 95% confidence interval for the difference is {(ci[0] * 100).toFixed(1)} to +{(ci[1] * 100).toFixed(1)} percentage points, which includes zero.</p>
        <div className="tablewrap"><table><caption>Three countries excluded from training (earlier V1 model)</caption><thead><tr><th>Region</th><th>Pairs</th><th>Elevated</th><th>Predictive model</th><th>Historical ratio</th><th>Earlier elevated days</th><th>AUROC, model</th></tr></thead><tbody>{Object.entries(b.export.geographic_risk).map(([k, g]) => { const ms = ['learned_ranker', 'ratio_prior_reference', 'previous_elevated_frequency'], best = Math.max(...ms.map((x) => g.methods[x].hits)); return <tr key={k}><th scope="row">{PLACE[k] ?? k}</th><td>{g.samples}</td><td>{g.positives}</td>{ms.map((m) => <td key={m} className={g.methods[m].hits === best ? 'best' : ''}>{g.methods[m].hits} of {g.methods[m].top_k}</td>)}<td>{g.methods.learned_ranker.auroc.toFixed(3)}</td></tr> })}</tbody></table></div>
        <Note>A simple rule performed best in two of these three regions. For this reason, a model score alone never assigns the highest priority.</Note>
        <div className="two">
          <div><h3>Thermal power forecast, Permian</h3><Facts rows={[['Mean absolute error, model', `${f.selected_mae_mw.toFixed(3)} MW`], ['Mean absolute error, rolling median', `${f.baseline_mae_mw.toFixed(3)} MW`], ['Reduction', `${pct(f.relative_mae_reduction, 1)} (95% CI ${f.date_block_bootstrap_95pct_ci_mw.map((x) => x.toFixed(3)).join(' to ')} MW)`], ['Test sample', `${f.samples.toLocaleString('en')} observations from ${f.cells} cells, ${day(f.target[0])} to ${day(f.target[1])}`], ['Coverage of the nominal 90% interval', pct(f.final_empirical_coverage, 1)]]} /></div>
          <div><h3>Class imbalance and evaluation metrics</h3><p>Elevated activity is uncommon. In the six held-out regions, predicting “not elevated” for every observation would be correct {pct(no.always_normal, 2)} of the time. The model's accuracy is {pct(no.accuracy.accuracy, 2)}, so accuracy alone is not informative. Precision among the highest-ranked cases better reflects the model's purpose, which is to prioritise review.</p></div>
        </div></Fold>
        <Fold id="reliability" title="Calibration and data leakage" hint={`Why the app shows ranks. ${Object.values(e.leakage_audit).filter((a) => a.passed).length} of ${Object.keys(e.leakage_audit).length} leakage checks passed`}><h3 id="calibration">Why the app shows ranks, not percentages</h3><Calibration e={e} />
          <h3 id="leakage">Checks for data leakage</h3><Facts rows={Object.entries(e.leakage_audit).map(([k, a]) => [k.replace(/^./, (x) => x.toUpperCase()), <>{a.passed ? 'Passed' : 'Failed'}<small>{a.how}</small></>])} /></Fold>
        <Fold id="models" title="Model architecture" hint="What each frozen model is and where it applies"><p>The regional predictive ensemble averages gradient-boosted trees from CatBoost and XGBoost, in four models with equal weight. Its 269 inputs describe the thermal history of a location and its neighbours, the satellite viewing geometry and the time of year. It does not use coordinates, images, flare records or atmospheric data. It was trained on eight regions with data up to {day(e.logistic_baseline.last_training_day)}.</p><div className="tablewrap"><table><thead><tr><th>Region and sensor</th><th>Elevated-activity risk</th><th>Conditional thermal power</th><th>Condition for use</th><th>Current cells</th></tr></thead><tbody>{ROUTES.map(([w, k, i, c]) => <tr key={k}><th scope="row">{w}</th><td>{MODEL[k]}</td><td>{i}</td><td>{c}</td><td>{s.risk_models[k] ?? 0}</td></tr>)}</tbody></table></div>
        <Note>Outside the Permian, the trained thermal power model did not outperform a rolling median, so the rolling median is used. All models are frozen and are not retrained on new observations.</Note></Fold>
        <Fold id="replay" title="Historical replay" hint="An archived Permian V1 ranking, then what was observed the next day"><p>The replay uses the earlier Permian V1 models. It is not a current forecast and is separate from the regional test above.</p><Replay /></Fold>
        <Fold id="sources" title="Data, sources and references" hint={`Observed ${day(s.observation_date)}. Measurements, licences and scientific papers`}><h3 id="dataset">Current dataset</h3><Facts rows={[['Observation date', day(s.observation_date)], ['Retrieved', s.retrieval.retrieved_utc ? utc(s.retrieval.retrieved_utc) : 'not recorded'], ['Thermal detections processed', s.retrieval.readings?.toLocaleString('en') ?? 'not recorded'], ['File integrity checks passed', `${s.integrity.checks_passed} of ${s.integrity.checks_total}`], ['Dataset identifier', s.snapshot_id]]} />
          {s.integrity.checks && <details><summary>View {plural(Object.keys(s.integrity.checks).length, 'integrity check')}</summary><ul>{Object.entries(s.integrity.checks).map(([k, ok]) => <li key={k}>{ok ? 'Passed' : 'Failed'}: {k}</li>)}</ul><p>These checks verify the files, not scientific accuracy.</p></details>}
          <h3>Sources</h3><div className="tablewrap"><table><thead><tr><th>Source</th><th>Measurement</th><th>Coverage in HEATPRINT</th></tr></thead><tbody>
          <tr><th scope="row">NASA FIRMS, VIIRS 375 m</th><td>Fire radiative power per thermal pixel, MW</td><td>{s.regions.length} monitored areas, {s.regions.filter((x) => x.observed_cells).length} with detections on {day(s.observation_date)}. Near-real-time data may be revised</td></tr>
          <tr><th scope="row">World Bank flaring estimates</th><td>Estimated annual gas volume, million m³</td><td>Global, 2012 to 2025. Historical context only</td></tr>
          <tr><th scope="row">Global Energy Monitor</th><td>Oil and gas field centroids</td><td>7,055 located records, global. Some locations are approximate</td></tr>
          <tr><th scope="row">Copernicus Sentinel-2</th><td>Reflected light, 10 to 20 m. Not a temperature measurement</td><td>{withPictures} cells in the current dataset. Contains modified Copernicus Sentinel data 2026</td></tr>
          <tr><th scope="row">Copernicus Sentinel-5P</th><td>Atmospheric gas columns over several kilometres</td><td>Regional context for the same {withPictures} cells, with missing data in places</td></tr>
          <tr><th scope="row">CAMS</th><td>Regional atmospheric composition forecast</td><td>Permian, context only</td></tr>
          <tr><th scope="row"><a href="https://cloudless.eox.at/" target="_blank" rel="noreferrer">EOxCloudless</a> by EOX IT Services GmbH</th><td>Sentinel-2 cloudless optical mosaic, modified Copernicus Sentinel data 2025</td><td>Global map background, not dated case evidence (educational and non-commercial use)</td></tr>
          <tr><th scope="row">Natural Earth, AWS Terrain Tiles</th><td>Coastlines, roads and elevation</td><td>Map drawing only. Terrain compiled from SRTM, GMTED2010, ETOPO1 and others</td></tr></tbody></table></div>
        <Note>The orbital artwork on the home page is an original illustration, not satellite imagery.</Note><h3>Scientific references</h3><ul className="refs">
          <li>Schroeder et al. (2014). The new VIIRS 375 m active fire detection data product. <i>Remote Sensing of Environment</i> 143. <a href="https://doi.org/10.1016/j.rse.2013.12.008" target="_blank" rel="noreferrer">doi:10.1016/j.rse.2013.12.008</a></li>
          <li>Elvidge et al. (2016). Methods for global survey of natural gas flaring from VIIRS data. <i>Energies</i> 9(1). <a href="https://doi.org/10.3390/en9010014" target="_blank" rel="noreferrer">doi:10.3390/en9010014</a></li>
          <li>Prokhorenkova et al. (2018). CatBoost: unbiased boosting with categorical features. <a href="https://arxiv.org/abs/1706.09516" target="_blank" rel="noreferrer">arXiv:1706.09516</a></li>
          <li>Chen and Guestrin (2016). XGBoost: a scalable tree boosting system. <a href="https://doi.org/10.1145/2939672.2939785" target="_blank" rel="noreferrer">doi:10.1145/2939672.2939785</a></li>
          <li><a href="https://www.earthdata.nasa.gov/data/tools/firms/faq" target="_blank" rel="noreferrer">NASA FIRMS questions and disclaimer</a></li></ul></Fold>
        <p className="credit"><b>Designed and developed by Mahij Gosai &amp; Preeti Gorial.</b> ForgeHacks December 2026, AI for Social Good.</p></section>
    </main>
  )
}
/** One comparison and three figures. The intervals and the other baselines are in Complete benchmarks. */
function Headline({ e }: { e: Evaluation }) {
  const c = e.cohort, R = e.ranking, top = 0.4, at = (r: number) => `${(r / top) * 100}%`
  const rows: [string, string, number, string, string][] = [['Predictive ensemble', 'the model used in the app', R.model.rate, `${R.model.elevated_in_top_tenth} of ${R.model.selected}`, 'us'], ['Logistic regression', 'a simpler trained model', R.logistic.rate, `${R.logistic.elevated_in_top_tenth} of ${R.logistic.selected}`, ''], ['Historical ratio', 'latest day against its median', R.ratio.rate, `${R.ratio.elevated_in_top_tenth} of ${R.ratio.selected}`, ''], ['Random selection', 'the share of all pairs', c.base_rate, `${c.elevated} of ${c.pairs.toLocaleString('en')}`, '']]
  return <>
    <p className="lede">The regional predictive ensemble was evaluated on <b>{c.pairs.toLocaleString('en')} labelled pairs</b> of consecutive observed days, in <b>{c.regions.length} regions excluded from its training</b>. The chart shows how many of each method's top 10% were elevated the next day.</p>
    <div className="versus">{rows.map(([n, sub, v, k, cls]) => <div key={n} className={cls}><span><b>{n}</b>{sub}</span><div aria-hidden="true"><i style={{ width: at(v) }} /></div><strong>{pct(v, 2)}<small>{k}</small></strong></div>)}</div>
    <dl className="metrics m3 how3">
      <div><dt>Labelled pairs</dt><dd><b>{c.pairs.toLocaleString('en')}</b><small>{day(c.target_days[0], false)} to {day(c.target_days[1])}</small></dd></div>
      <div><dt>Regions excluded from training</dt><dd><b>{c.regions.length}</b><small>{c.sites} separate sites</small></dd></div>
      <div><dt>Compared with random selection</dt><dd><b>{R.model.lift_over_base.toFixed(1)}×</b><small>as many elevated locations in the top 10%</small></dd></div>
    </dl>
    <p><b>This reproduces a holdout that had already been opened. It is not a new blind test.</b> {pct(1 - R.model.rate, 2)} of the model's top picks were not elevated. The app's investigation priority scores {pct(R.queue.rate, 1)} on this measure, because it also looks for steady heat with no catalogued flare nearby. <Link to="#benchmarks">See the complete benchmarks</Link></p>
  </>
}
/** A forecast that can be checked. The result of every area's top-ranked location is given with it, so one success is not read as accuracy. */
function Example({ leads }: { leads: Lead[] }) {
  const first = leads.filter((l) => l.risk_rank_within_region_sensor === 1 && l.outcome), hit = first.find((l) => l.outcome === 'elevated'), { data: c } = useApi<CaseFile>(hit ? `/api/cases/${hit.case_id}` : null), n = (k: string) => first.filter((l) => l.outcome === k).length
  if (!c?.outcome) return null
  const o = c.outcome, when = day(o.target_date, false)
  return <div className="nextcheck how-ex"><div><h3>A historical forecast you can check: {placeName(c).replace(/^Near/, 'near')}</h3>
    <p>With data up to {day(c.observation_date, false)}, the model ranked it <b>{c.risk_rank_within_region_sensor} of {c.risk_eligible_count}</b> in its monitored area, the {c.region_label}. On {when} satellites recorded <b>{mw(o.observed_mw)}</b>, against an earlier median of <b>{mw(o.reference_mw)}</b>.{o.first_observed_utc && ` The forecast was generated at ${clock(c.generated_utc)} UTC that day, and the heat was detected at ${clock(o.first_observed_utc)} UTC.`}</p>
    <p>One result is an example, not a measure of accuracy. Of the {first.length} top-ranked locations, one per area, {n('elevated')} were elevated, {n('not_elevated')} were not, and {n('not_detected')} were not detected again, so they cannot be scored. The model was trained on earlier data from this area, so this example is separate from the six-region test above.</p></div>
    <Link className="btn btn-hot" to={`/cases/${c.case_id}?tab=history`}>Open this forecast</Link></div>
}
const WAYS: [Method, string, string][] = [['ml', 'Predictive model', 'Conditional elevated-activity risk'], ['anomaly', 'Historical anomaly ratio', 'Latest observation relative to the earlier median'], ['heatprint', 'Priority order in the app', 'Rules, records and model rank combined'], ['intensity', 'Highest intensity', 'Largest thermal power on the day']]
/** Every ranking of the same observations, each given the same number of picks. All values come from evaluation.json. */
function Test({ e }: { e: Evaluation }) {
  const c = e.cohort, R = e.ranking, top = 0.4, g = e.priority_groups, gap = R.logistic.model_minus_this_ci95!, rows = Object.entries(R).sort((a, b) => b[1].rate - a[1].rate), sub: Record<string, string> = { model: 'the model used in the app', logistic: 'a simpler trained model', ratio: 'latest day against its median', queue: 'rules, records and model rank', power: 'strongest heat first', days30: 'most frequent first' }
  return <>
    <p className="lede"><b>{pct(R.model.rate, 1)} of its top picks were elevated the next day, against {pct(c.base_rate, 1)} of all observations.</b> Each method picked its top {R.model.selected} of {c.pairs.toLocaleString('en')} observations, in {c.regions.length} regions the model had never seen.</p>
    <div className="versus" style={{ '--base': c.base_rate / top } as React.CSSProperties}>
      {rows.map(([k, m]) => <div key={k} className={k === 'model' ? 'us' : k === 'queue' ? 'q' : ''}><span><b>{m.label.replace(/ \(.*|, five features/, '')}</b>{sub[k]}</span><div aria-hidden="true"><i style={{ width: `${(m.rate / top) * 100}%` }} /><u style={{ left: `${(m.ci95[0] / top) * 100}%`, width: `${((m.ci95[1] - m.ci95[0]) / top) * 100}%` }} /></div><strong>{pct(m.rate, 1)}<small>{m.elevated_in_top_tenth} of {m.selected}</small></strong></div>)}
      <p><i />Dashed line: {pct(c.base_rate, 1)}, the rate over all observations. Thin bars: 95% intervals, resampling {c.sites} whole sites.</p>
    </div>
    <p>The closest alternative is a logistic regression. The model is ahead of it by {((R.model.rate - R.logistic.rate) * 100).toFixed(1)} percentage points (95% interval {(gap[0] * 100).toFixed(1)} to {(gap[1] * 100).toFixed(1)}). {pct(1 - R.model.rate, 1)} of the model's top picks were not elevated.</p>
    <Note><b>The priority order in the app scores lower on this test, and that is expected.</b> It also looks for steady heat with no catalogued flare nearby, which is rarely followed by a rise: {pct(g.persistent_uncatalogued.rate, 1)} of those were elevated the next day, compared with {pct(g.corroborated_rise.rate, 1)} of corroborated rises with a high model rank. This test measures next-day heat. It does not measure whether a priority leads to a useful investigation.</Note>
  </>
}
function Calibration({ e }: { e: Evaluation }) {
  const k = e.calibration, off = Object.entries(k.predicted_over_observed_by_region).sort((a, b) => a[1] - b[1]), name = (r: string) => r.replace(/_/g, ' ').replace(/^./, (x) => x.toUpperCase())
  return <>
    <p>Over all six regions, the model's stated probabilities were close to what happened. Region by region they were not: they ranged from {off[0][1].toFixed(2)} times the observed rate in {name(off[0][0])} to {off[off.length - 1][1].toFixed(2)} times in {name(off[off.length - 1][0])}. A percentage would look more certain than it is in a new region, so the app shows a rank.</p>
    <div className="tablewrap"><table><thead><tr><th>Stated probability</th><th>Observations</th><th>Mean stated</th><th>Share elevated</th><th>95% interval</th></tr></thead><tbody>{k.bins.map((b) => <tr key={b.from}><th scope="row">{pct(b.from)} to {pct(b.to)}</th><td>{b.n.toLocaleString('en')}</td><td>{pct(b.mean_predicted, 1)}</td><td>{pct(b.observed_rate, 1)}</td><td>{pct(b.ci95[0], 1)} to {pct(b.ci95[1], 1)}</td></tr>)}</tbody></table></div>
    <p>{k.rule}</p>
  </>
}
function CompareDetail({ r }: { r: Ranking }) {
  const c = r.cohort, p = r.pooled
  return <>
      <p>The test contains {c.pairs.toLocaleString('en')} observations from {c.places} grid cells between {day(c.target_days[0])} and {day(c.target_days[1])}, using NOAA-20 and NOAA-21 only. A selection counts as elevated when the next-day median is at least twice that of the previous seven observed days and at least 1 MW higher. A further {c.not_seen_again.toLocaleString('en')} observations had no detection the next day. Their outcomes are unobserved and are excluded rather than counted as incorrect. The model, thresholds and review budget were fixed before scoring.</p>
      <div className="tablewrap"><table><thead><tr><th>Ranking method</th><th>AUROC</th><th>Average precision</th><th>Elevated among {p.ml.reviewed}</th><th>Recall</th><th>Precision among the daily top 10%, observed outcomes only</th></tr></thead><tbody>{WAYS.map(([k, label]) => <tr key={k}><th scope="row">{label}</th><td>{p[k].auroc.toFixed(3)}</td><td>{p[k].average_precision.toFixed(3)}</td><td>{p[k].elevated_found}</td><td>{pct(p[k].recall, 1)}</td><td>{pct(r.daily_tenth[k].precision_among_seen_again, 1)}</td></tr>)}</tbody></table></div>
      <p>Average precision summarises precision across all ranking thresholds. Recall is the share of all elevated observations that each method selected.</p>
      <div className="tablewrap"><table><caption>Elevated observations identified, by region</caption><thead><tr><th>Region</th><th>Observations</th><th>Review budget</th><th>Predictive model</th><th>Historical ratio</th><th>Full queue</th><th>Highest intensity</th></tr></thead><tbody>{Object.entries(r.by_region).map(([k, g]) => <tr key={k}><th scope="row">{k.replace(/_/g, ' ').replace(/^./, (x) => x.toUpperCase())}</th><td>{g.pairs.toLocaleString('en')}</td><td>{g.ml.reviewed}</td>{(['ml', 'anomaly', 'heatprint', 'intensity'] as const).map((m) => <td key={m}>{g[m].elevated_found}</td>)}</tr>)}</tbody></table></div>
      <p>These outcomes had been examined in an earlier evaluation, so this is a reproduction rather than a new independent blind test. It reproduces all {r.reproduction.rows_equal_to_stored_evaluation.toLocaleString('en')} stored scores from the source files and adds the other ranking methods. In Brazil, the model and the historical ratio performed equally.</p>
  </>
}
const Bars = ({ rows, base }: { rows: { k: string; label: string; v: number; note: string }[]; base: number }) => <div className="bars" style={{ '--base': `${(base / 0.4) * 100}%` } as React.CSSProperties}>{rows.map((r) => <div key={r.k} className={r.k === 'learned_ranker' ? 'us' : ''}><span>{r.label}</span><div><i style={{ width: `${(r.v / 0.4) * 100}%` }} /></div><b>{n2(r.v * 100).replace(/\.?0+$/, '')}%</b><em>{r.note}</em></div>)}<p><i />Dashed line: {pct(base, 1)}, the share expected from random selection</p></div>
