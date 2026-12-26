export type Priority = 'review_first' | 'watch' | 'routine_observed' | 'insufficient_history'

export interface Town { name: string; country: string; distance_km: number }
export type Result = 'elevated' | 'not_elevated' | 'no_baseline' | 'not_detected'
export interface Outcome { result: Result; observed_mw: number | null; pixels: number; reference_mw: number | null; first_observed_utc?: string | null; target_date: string; retrieved_utc: string }
export interface Item { text: string; source: string }
/** Written once on the server, so the page and the report always say the same thing. */
export interface Brief {
  headline: string; because: string; short: { supports: string[]; cautions: string[] }; supports: Item[]; cautions: Item[]; unknown: Item[]
  model: { rank: number | null; of: number | null; target_date: string; passed: boolean; text: string; outcome: string | null }
}
export interface Ranked { label: string; elevated_in_top_tenth: number; selected: number; rate: number; ci95: [number, number]; lift_over_base: number; auroc: number; average_precision: number; model_minus_this_ci95?: [number, number] }
/** reports/evaluation/evaluation.json, written by scripts/evaluate.py. */
export interface Evaluation {
  created_utc: string; label: string; data: string; test_history: string; uncertainty: string
  cohort: { regions: string[]; cells: number; sites: number; pairs: number; elevated: number; base_rate: number; not_seen_again: number; target_days: [string, string] }
  ranking: Record<'model' | 'logistic' | 'ratio' | 'days30' | 'power' | 'queue', Ranked>
  calibration: { bins: { from: number; to: number; n: number; mean_predicted: number; observed_rate: number; ci95: [number, number] }[]; expected_calibration_error: number; predicted_over_observed_by_region: Record<string, number>; percentages_supported: boolean; rule: string }
  by_region: Record<string, { pairs: number; elevated: number; base_rate: number; selected: number; auroc: number; elevated_in_top_tenth: Record<string, number> }>
  priority_groups: Record<'corroborated_rise' | 'persistent_uncatalogued' | 'watch' | 'routine', { pairs: number; elevated: number; rate: number; ci95: [number, number] }>
  logistic_baseline: { features: string[]; training_rows: number; last_training_day: string }; leakage_audit: Record<string, { passed: boolean; how: string }>
}

export interface Region { id: string; label: string; country: string; bbox: [number, number, number, number] | null; observed_cells: number; eligible: number
  retrieval: null | { files: number; window_start: string; readings: number; days_with_readings: number; last_reading: string | null; satellites: string[] } }
export interface Status {
  snapshot_id: string; observation_date: string; generated_utc: string; models_computed_utc: string | null; cases: number
  by_priority: Partial<Record<Priority, number>>; risk_models: Record<string, number>; regions: Region[]; catalog_note: string; forecast_scope: string
  retrieval: { retrieved_utc: string | null; readings: number | null; kind: 'bundled' | 'refreshed' }; model_version: string | null; decision: string | null
  integrity: { checks_passed: number | null; checks_total: number | null; interpretation: string | null; checks: Record<string, boolean> | null }
  copy: { demo: boolean; public: boolean }; last_reload_error: string | null; changed_on_disk: boolean; warnings: string[]
}
export interface RefreshState {
  state: 'never' | 'running' | 'done' | 'failed'; stage: string | null; error: string | null; started_utc: string | null; finished_utc: string | null; last_success_utc: string | null
  can_start: boolean; blocked: string | null; latest_complete_day: string; active_snapshot: string; active_day: string; active_retrieved_utc: string | null
}
export interface EvidenceState { state: 'idle' | 'running' | 'available' | 'unavailable' | 'failed'; stage: string | null; reason: string | null; checked_utc: string | null; can_start: boolean; blocked: string | null }
export interface Lead {
  case_id: string; queue_rank: number; region: string; region_label: string; country: string; in_country: string | null; place_name: string; cell_id: string; source_family: string; risk_model_version: string
  latitude: number; longitude: number; observation_date: string; priority: Priority; reason: string; next_step: string
  latest_observed_mw: number; prior_7_observed_median_mw: number | null; prior_observation_days: number; recent_distinct_observed_days: number
  today_pixel_count: number; today_approx_pass_count: number; earlier_escalated_days_30d: number; observed_escalation: boolean; historical_max_mw: number | null
  catalog_status: 'near_catalog' | 'unmatched_recent_pixels'; persistent_catalog_unmatched: boolean; strong_persistent_catalog_unmatched: boolean
  risk_probability_conditional: number | null; risk_rank_within_region_sensor: number | null; risk_eligible_count: number
  supports: string[]; cautions: string[]; has_context: boolean; forecast_mw: number | null; forecast_low_mw: number | null; forecast_high_mw: number | null
  nearest_field_name: string; nearest_field_km: number; catalog_distance_m: number | null; recent: [string, number][]; headline: string; near_place: Town | null; outcome: Result | null
}
export interface TimelinePoint { date: string; observed_median_mw: number; pixel_count: number; prior_reference_mw: number | null }
export interface Pixel { observed_utc: string; latitude: number; longitude: number; satellite: string; confidence: string; frp_mw: number; source: string }
export interface GeoPoint { latitude: number; longitude: number; endpoint_pixel?: number | null; operator?: string | null; status?: string | null }
export interface ContextLayer {
  /** Set when the exact pass is known. Older stored scenes only have a search window. */
  acquired_utc?: string; tile_cloud_percent?: number; days_before_observation?: number
  label: string; bounds: [number, number, number, number]; window: [string, string]; retrieved_utc: string; valid_fraction: number; cloud_fraction?: number | null
  source: string; resolution: string; note: string; bands?: string; description?: string; units?: string; qa_min_percent?: number
  stats?: { min: number; median: number; max: number; legend: [number, number, number] } | null
}
export interface SwirCheck {
  rule: string; meaning: string; candidates_in_scene: number
  clusters_near_cell: { latitude: number; longitude: number; raster_pixels: number; peak_b12_reflectance: number; distance_to_nearest_latest_pixel_m: number | null; distance_to_cell_center_m: number }[]
}
export interface Forecast {
  value_mw: number | null; target_date: string; interval_low_mw: number | null; interval_high_mw: number | null; historical_interval_nominal: number | null
  pilot_holdout_empirical_coverage: number | null; model: string; status: string; condition: string
}
export interface CaseFile extends Omit<Lead, 'headline' | 'outcome' | 'recent' | 'has_context' | 'forecast_mw' | 'forecast_low_mw' | 'forecast_high_mw' | 'nearest_field_name' | 'nearest_field_km' | 'catalog_distance_m'> {
  generated_utc: string; historical_p90_mw: number | null; snapshot_id: string; brief: Brief; near_place: Town | null; outcome: Outcome | null; image_base: string; retrieved_utc?: string | null; forecast_timing: string; queue_total?: number
  latest_catalog: { distance_m: number; catalog_id: string; year: number; estimated_flared_volume_million_m3: number | null; pixel_observed_utc: string; meaning: string }
  any_historical_catalog: { distance_m: number; catalog_id: string; year: number; pixel_observed_utc: string }
  nearest_field: { name: string; id: string; distance_km: number; location_accuracy: string; meaning: string }
  forecast: Forecast; timeline: TimelinePoint[]; latest_pixels: Pixel[]; limits: string[]
  geometry: { cell_polygon: [number, number][]; any_historical_catalog: GeoPoint | null; latest_catalog: GeoPoint | null; nearest_field: GeoPoint } | null
  context: { status: 'available' | 'preview_missing' | 'not_requested' | 'unavailable' | 'failed'; reason?: string; checked_utc?: string; layers?: Record<string, ContextLayer>; swir_check?: SwirCheck }
}
export interface FieldRecord { id: string; name: string; fuel: string | null; country: string | null; status: string | null; accuracy: string | null; operator: string | null; distance_km: number; lat: number; lon: number }
export interface FlareRecord { id: string; year: number; country: string; volume_million_m3: number | null; distance_km: number; lat: number; lon: number }
export interface Nearby {
  latitude: number; longitude: number; coverage: 'registry_only' | 'no_detections_in_export' | 'thermal_region'; region: Region | null; case_at_point: string | null; observation_date: string
  nearest_case: { case_id: string; distance_km: number; priority: Priority; region_label: string; latitude: number; longitude: number }[]
  fields: FieldRecord[] | null; flares: FlareRecord[] | null; search_radius_km: number
}
export interface SearchHit { type: 'region' | 'location' | 'place' | 'field'; id: string; label: string; detail: string; lat?: number; lon?: number; bbox?: [number, number, number, number] }
export interface ReplayPrediction {
  cell_id: string; latitude: number; longitude: number; origin_date: string; target_date: string; observed_median_mw: number; reference_mw: number
  forecast_mw: number; interval_low_mw: number; interval_high_mw: number; risk_probability_conditional: number; prior_observation_days: number; rank: number
}
export interface ReplayOutcome { cell_id: string; actual_observed_mw: number | null; observed_next_day: boolean; elevated_observed_activity: boolean | null }
export interface Report {
  case_id: string; title: string; cell_id: string; snapshot_id: string; composed_utc: string; priority: Priority; priority_label: string; queue_rank: number; queue_total: number; next_step: string
  latitude: number; longitude: number; observation_date: string; brief: Brief; summary: string[]; headline: [string, string, string][]
  pictures: { url: string; label: string; caption: string }[]; model_limits: string[]; location: [string, string][]; observations: [string, string][]; context: [string, string][]; pixels: Pixel[]
  forecast: { available: boolean; rows: [string, string][]; target_date: string; model: string; model_version: string; condition: string; timing: string }
  imagery_check: null | { found: SwirCheck['clusters_near_cell']; meaning: string; rule: string; scene: string }; limits: string[]; sources: string[]
}
export interface RankScore { auroc: number; average_precision: number; reviewed: number; elevated_found: number; precision: number; recall: number }
export type Method = 'intensity' | 'anomaly' | 'ml' | 'heatprint' | 'rise'
export interface Ranking {
  created_utc: string; cohort: { regions: number; places: number; origins: number; pairs: number; not_seen_again: number; elevated: number; share_elevated: number; target_days: [string, string] }
  reproduction: { rows_equal_to_stored_evaluation: number; checks: Record<string, boolean> }; pooled: Record<Method, RankScore>
  bootstrap95: { precision: Record<Method, [number, number]>; ml_minus: Record<Exclude<Method, 'ml'>, [number, number]> }
  daily_tenth: Record<Method, { listed: number; seen_again: number; unknown: number; elevated_found: number; precision_among_seen_again: number }>
  by_region: Record<string, { pairs: number; elevated: number } & Record<'intensity' | 'anomaly' | 'ml' | 'heatprint', { reviewed: number; elevated_found: number; auroc: number }>>
  queue_tiers: Record<string, { pairs: number; elevated: number; share_elevated: number }>; review_first_routes: Record<string, { pairs: number; elevated: number; share_elevated: number }>
}
