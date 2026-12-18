# 系統架構與開發實作計畫（IMPLEMENTATION PLAN）

> 本文件將 `reference/group-design/` 與 `reference/research-design/`（含 OpenSpec `personalized-weather-assistant`）之系統設計，轉化為低複雜度、高可測性、可快速部署展示之 **Python + Streamlit + SQLite** 實作藍圖。

---

## 1. 技術架構選型與理由

針對「研究專題轉換為可實際操作、可展示的 Web Application MVP」之目標，採用以下低複雜度但嚴謹分層的技術堆疊：

| 層級 | 選型方案 | 選用理由 |
|---|---|---|
| **程式語言與執行環境** | **Python 3.11+** | 兼具快速開發、資料處理、API 串接與 LLM 生態優勢，與研究資料管線無縫接軌。 |
| **Web UI 框架** | **Streamlit** | 無需維護獨立前後端（React/FastAPI CORS/狀態同步），可用純 Python 快速建構多頁籤互動表單、即時解析確認面板、三層式建議卡片、行後回饋與使用者切換介面；支援一鍵部署至 Streamlit Community Cloud 或 Docker。 |
| **核心領域層設計** | **純 Python 模組化套件（`src/pwa/`）** | **UI 與核心邏輯嚴格解耦**：所有 11 個模組之業務邏輯、規則引擎與驗證皆在 `src/pwa/` 實作，Streamlit（`app/`）僅作為薄呈現層。這讓單元測試、CLI 實驗跑批（Baseline A/B/Proposed）完全不依賴 UI。 |
| **資料模型與驗證** | **Pydantic v2** | 提供強型別 schema 驗證、不可變快照序列化（JSON dump/load）與 LLM 結構化輸出解析驗證。 |
| **資料庫與持久化** | **SQLite（內建 `sqlite3`）** | 零維運單檔資料庫，足以分離儲存 `user_profiles`、`itinerary_runs`（含不可變快照與決策）、`feedback_records` 及 `preference_update_candidates`；可隨時備份或匯出進行研究分析。 |
| **HTTP 客戶端與快取** | **httpx + Tenacity（重試）+ SQLite/記憶體 TTL 快取** | 支援逾時控制、指數退避重試，並透過 TTL 快取減少重複呼叫 CWA/MOENV API 以避免觸發限流。 |
| **LLM 整合與保護** | **統一 `LLMClient` Adapter（支援 OpenAI / Gemini / Mock）+ `FidelityVerifier`** | 支援真實 LLM 與離線 Mock 雙模式；所有 LLM 輸出均通過數值、警示、限制檢查，不通過即確定性退回結構化輸出。 |
| **自動化測試** | **pytest + JSON Fixtures** | 支援離線確定性測試（不依賴網路與外部 API Key）與可選連線煙霧測試（Smoke Test）。 |

---

## 2. 既有 11 個系統模組整理與依賴關係

依 `DESIGN.md` §4 與 OpenSpec `design.md`，系統完整保留 11 個模組與其資料依賴鏈：

### 2.1 模組總覽表

| 編號 | 模組名稱 | 核心職責 | 主要輸入 | 主要輸出 | MVP 實作對應模組 |
|---|---|---|---|---|---|
| **M1** | 使用者介面（User Interface） | 多站行程建立/編輯、NL 輸入與確認框、偏好管理、三層結果渲染、問卷填寫 | 使用者操作 | 表單請求、畫面渲染 | `app/streamlit_app.py` + `app/pages/*` |
| **M2** | 行程與需求解析（Itinerary & Requirement Parsing） | 驗證結構化表單欄位；呼叫 LLM 解析 NL 補充為草稿並標記歧義待確認 | 使用者輸入（表單 / NL 文字） | `DraftItinerarySegment[]`（含 `needs_confirmation`） | `src/pwa/parsing/itinerary_parser.py` |
| **M3** | 地點與時段標準化（Location & Timeframe Normalization） | 驗證臺灣地點，解析經緯度、鄉鎮市區、空品區與正規化起訖時間；排除站間路徑 | `DraftItinerarySegment[]` | `ItinerarySegment[]` | `src/pwa/normalization/taiwan_geo.py` |
| **M4** | 帳號、偏好與記憶管理（Account, Preference & Memory Mgmt） | 管理版本化 `UserProfile`、不可變行程決策紀錄、回饋與待確認更新 | 使用者切換、偏好編輯、確認動作 | `UserProfile`, `TripRunRecord` | `src/pwa/storage/repository.py` |
| **M5** | 氣象與空品資料取得（Weather & Air Quality Retrieval） | 呼叫 CWA（`F-D0047-089`/`091`）與 MOENV（`AQX_P_432`/`AQF_P_01`），保留來源 metadata | `ItinerarySegment` | `RawWeatherPayload`, `RawAirQualityPayload` | `src/pwa/clients/cwa_client.py`, `moenv_client.py` |
| **M6** | 資料品質與時空對齊（Data Quality & Spatiotemporal Alignment） | 依時段選擇空品源、計算測站距離、檢核發布時間/有效時段/缺漏，產出品質旗標 | 原始資料、`ItinerarySegment` | `EnvironmentalSnapshot`（含 `qualityFlags`） | `src/pwa/alignment/quality_aligner.py` |
| **M7** | 規則決策引擎（Rule Decision Engine） | 依版本化規則評估降雨、UV、空品（含主要污染物差異）、冷熱舒適與品質降級 | `EnvironmentalSnapshot`, `ItinerarySegment`, `UserProfile` | `SegmentDecision`（含 `ruleId`, `evidence`, `limitations`） | `src/pwa/rules/engine.py` |
| **M8** | 行程建議彙整器（Trip Recommendation Aggregator） | 合併多站重複提醒、強制重要健康防護高於舒適偏好排序、保留各站依據 | `SegmentDecision[]` | `TripRecommendation` | `src/pwa/rules/aggregator.py` |
| **M9** | LLM 解釋與追問處理（LLM Explanation & Follow-up） | 依 `TripRecommendation` 生成自然語言摘要並回答「為什麼」，執行忠實度檢核與失敗退回 | `TripRecommendation`, 使用者追問 | `ExplanationResult`（含 `is_fallback` 旗標） | `src/pwa/llm/explainer.py`, `verifier.py` |
| **M10** | 結果、證據與限制呈現（Result Presentation） | 將結構化與文字解釋組裝為三層視圖：主要行動 → 簡短原因 → 來源/時間/限制 | `TripRecommendation`, `ExplanationResult` | 三層式 UI ViewModel | `src/pwa/presentation/presenter.py` + `app/components/` |
| **M11** | 行後問卷與偏好更新候選（Post-Trip Survey & Update Candidates） | 儲存 `FeedbackRecord`，分析歷史回饋模式產出 `PreferenceUpdateCandidate`（不改健康規則） | 問卷輸入、歷史行程紀錄 | `FeedbackRecord`, `PreferenceUpdateCandidate` | `src/pwa/feedback/analyzer.py` |

### 2.2 模組依賴關係圖（Dependency DAG）

```mermaid
flowchart TD
    M1[M1 使用者介面] --> M2[M2 行程與需求解析]
    M1 --> M4[M4 偏好與記憶管理]
    M1 --> M11[M11 行後問卷與偏好候選]
    M2 --> M3[M3 地點與時段標準化]
    M3 --> M5[M5 氣象與空品資料取得]
    CWA[(CWA OpenData API)] --> M5
    MOENV[(MOENV OpenData API)] --> M5
    M5 --> M6[M6 資料品質與時空對齊]
    M6 --> M7[M7 規則決策引擎]
    M4 --> M7
    M7 --> M8[M8 行程建議彙整器]
    M8 --> M4
    M8 --> M9[M9 LLM 解釋與追問]
    M9 --> M10[M10 三層結果呈現]
    M8 --> M10
    M10 --> M1
    M11 --> M4
```

**關鍵依賴邊界說明**：
- **單向不可逆決策流**：`M5 → M6 → M7 → M8` 構成確定性計算核心；`M9` 位於 `M8` 下游且**不得**反向修改 `M7/M8` 之結構化輸出。
- **持久化閉環**：`M8` 完成後立即透過 `M4` 持久化快照與決策（確保即使 `M9` 失敗或重試，原始決策可重現）；`M11` 產生的候選必須寫入 `M4` 待確認佇列，經 `M1` 使用者點擊確認後才更新 `UserProfile`。

---

## 3. 程式目錄結構設計

```text
final/
├── docs/                                # 規劃與規格文件（本階段產出）
│   ├── REQUIREMENTS.md
│   ├── IMPLEMENTATION_PLAN.md
│   └── TASKS.md
├── reference/                           # 【唯讀保留】原始研究與 OpenSpec 文件
│   ├── group-design/
│   └── research-design/
├── data/                                # 靜態對照表與測試 Fixtures
│   ├── taiwan_townships.json            # 臺灣 368 鄉鎮市區、縣市、代表經緯度、對應空品區
│   ├── air_quality_areas.json           # 環境部 10 大空品區對照表
│   └── fixtures/                        # 離線 API Mock 回應與 6 大評估情境樣本
│       ├── cwa_f_d0047_089_sample.json
│       ├── cwa_f_d0047_091_sample.json
│       ├── moenv_aqx_p_432_sample.json
│       └── moenv_aqf_p_01_sample.json
├── src/
│   └── pwa/                             # Personalized Weather Assistant 核心套件
│       ├── __init__.py
│       ├── config.py                    # 環境變數、API Keys、TTL、新鮮度與距離門檻設定
│       ├── models.py                    # 6 大核心 Pydantic 資料模型與列舉型別
│       ├── parsing/                     # M2: 表單驗證 + NL 補充解析（含歧義標記）
│       │   ├── __init__.py
│       │   └── itinerary_parser.py
│       ├── normalization/               # M3: 臺灣地點/鄉鎮/空品區/時段標準化
│       │   ├── __init__.py
│       │   └── taiwan_geo.py
│       ├── clients/                     # M5: CWA / MOENV / LLM 外部介面與 Mock Adapter
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── cwa_client.py
│       │   ├── moenv_client.py
│       │   └── llm_client.py
│       ├── alignment/                   # M6: 時空對齊、測站距離計算與品質旗標判定
│       │   ├── __init__.py
│       │   └── quality_aligner.py
│       ├── rules/                       # M7 & M8: 版本化領域規則與跨站彙整器
│       │   ├── __init__.py
│       │   ├── thresholds.py            # 官方指引對應之門檻常數與 ruleId 註冊表
│       │   ├── engine.py
│       │   └── aggregator.py
│       ├── llm/                         # M9: 證據綁定解釋生成、忠實度驗證與結構化 Fallback
│       │   ├── __init__.py
│       │   ├── explainer.py
│       │   └── verifier.py
│       ├── presentation/                # M10: 三層式結果組裝器（ViewModel）
│       │   ├── __init__.py
│       │   └── presenter.py
│       ├── storage/                     # M4: SQLite 資料庫初始化與分離儲存 Repository
│       │   ├── __init__.py
│       │   ├── database.py
│       │   └── repository.py
│       ├── feedback/                    # M11: 回饋儲存與偏好更新候選產生邏輯
│       │   ├── __init__.py
│       │   └── analyzer.py
│       ├── pipeline.py                  # 端到端編排器（對應 Algorithm 1）
│       └── evaluation/                  # [Phase 6] Baseline A / B / Proposed 對照跑批
│           ├── __init__.py
│           ├── baselines.py
│           └── runner.py
├── app/                                 # M1: Streamlit Web Application 介面層
│   ├── streamlit_app.py                 # 主入口與側邊欄（使用者切換、資料模式顯示）
│   ├── pages/
│   │   ├── 1_行程規劃與建議.py          # 多站輸入、NL 解析確認、三層式建議與追問
│   │   ├── 2_個人偏好設定.py            # UserProfile 管理與待確認更新候選審核
│   │   └── 3_歷史紀錄與行後回饋.py      # 歷史快照重現檢視與行後問卷提交
│   └── components/
│       └── recommendation_cards.py      # 三層式卡片元件（Action / Reason / Evidence）
├── tests/                               # pytest 自動化測試（對應每個 Phase）
│   ├── test_models_and_storage.py
│   ├── test_parsing_and_normalization.py
│   ├── test_clients_and_alignment.py
│   ├── test_rule_engine_and_aggregator.py
│   ├── test_llm_explainer_and_verifier.py
│   ├── test_feedback_and_candidates.py
│   └── test_e2e_scenarios.py
├── .env.example
├── pyproject.toml
└── README.md
```

---

## 4. 核心資料模型設計（`src/pwa/models.py`）

完全對齊 `DESIGN.md` §6 的 6 大概念實體，並補足彙整與品質旗標所需之強型別定義：

### 4.1 列舉與共用值物件

- `QualityFlag`（`Enum`）：`missing` | `stale` | `spatially-coarse` | `unavailable`
- `AlertCategory`（`Enum`）：`rain` | `uv` | `air_quality` | `thermal_comfort` | `data_quality`
- `AlertPriority`（`Enum`）：
  - `critical_health`（高優先級官方健康/安全防護，如高 UV、AQI > 100、大雨高風險）
  - `standard_protection`（一般防護準備，如中度降雨或普通偏敏感空品提醒）
  - `comfort`（冷熱舒適建議，可依個人偏好調整門檻與排序，**永遠排在防護提醒之後**）
  - `limitation_notice`（資料限制或降級通知）
- `OutdoorExposureLevel`（`Enum`）：`low`（室內為主/極短移動）、`moderate`（一般戶外/通勤步行）、`high`（長時間戶外活動/運動）
- `DataSourceType`（`Enum`）：`cwa_township_3d` | `cwa_township_7d` | `moenv_realtime_station` | `moenv_aqf_p_01` | `unavailable`

### 4.2 六大核心實體與彙整模型

```python
class ExplicitPreferences(BaseModel):
    rain_tolerance: Literal["averse", "balanced", "tolerant"] = "balanced"
    sun_protection_priority: Literal["high", "medium", "low"] = "medium"
    air_quality_alert_sensitivity: Literal["high", "medium", "low"] = "medium"
    thermal_preference: Literal["cold_sensitive", "balanced", "heat_sensitive"] = "balanced"

class UserProfile(BaseModel):
    user_id: str
    display_name: str
    explicit_preferences: ExplicitPreferences
    confirmed_preference_version: int = 1
    created_at: datetime
    updated_at: datetime

class DraftItinerarySegment(BaseModel):
    place_name: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    activity_type: str | None = None
    outdoor_exposure_level: OutdoorExposureLevel | None = None
    ambiguous_fields: list[str] = Field(default_factory=list)
    needs_confirmation: bool = False
    validation_errors: list[str] = Field(default_factory=list)

class ItinerarySegment(BaseModel):
    segment_id: str
    itinerary_id: str
    place_name: str
    latitude: float
    longitude: float
    county: str
    township: str
    air_quality_area: str
    start_time: datetime
    end_time: datetime
    activity_type: str
    outdoor_exposure_level: OutdoorExposureLevel

class WeatherSnapshotData(BaseModel):
    temperature: float | None = None          # °C
    apparent_temperature: float | None = None # °C (選用)
    humidity: float | None = None             # %
    precipitation_probability: float | None = None # %
    uv_index: float | None = None             # UVI
    weather_description: str | None = None

class AirQualitySnapshotData(BaseModel):
    aqi: int | None = None
    major_pollutant: str | None = None        # e.g. "PM2.5", "O3", "PM10"
    pollutant_values: dict[str, float] = Field(default_factory=dict)
    station_name: str | None = None
    station_distance_km: float | None = None
    air_quality_area: str | None = None
    forecast_date: date | None = None
    time_period: str | None = None

class SourceMetadata(BaseModel):
    source_type: DataSourceType
    source_name: str
    spatial_reference: Literal["township", "station", "air-quality-area", "none"]
    observed_or_forecast_time: str | None = None
    published_at: datetime | None = None
    fetched_at: datetime

class EnvironmentalSnapshot(BaseModel):
    segment_id: str
    weather_metadata: SourceMetadata
    air_quality_metadata: SourceMetadata
    weather: WeatherSnapshotData
    air_quality: AirQualitySnapshotData
    quality_flags: list[QualityFlag] = Field(default_factory=list)
    quality_notes: list[str] = Field(default_factory=list)

class AlertItem(BaseModel):
    category: AlertCategory
    priority: AlertPriority
    recommended_action: str
    short_reason: str
    is_mandatory_health: bool = False
    rule_id: str
    source_fields: dict[str, Any] = Field(default_factory=dict)
    profile_factors: dict[str, Any] = Field(default_factory=dict)

class SegmentDecision(BaseModel):
    segment_id: str
    place_name: str
    township: str
    start_time: datetime
    end_time: datetime
    alerts: list[AlertItem]
    limitations: list[str]
    rule_version: str
    preference_version: int

class TripRecommendation(BaseModel):
    run_id: str
    itinerary_id: str
    user_id: str
    preference_version: int
    rule_version: str
    summary_actions: list[dict[str, Any]]     # 合併去重後的全程行動優先列表（防護必高於舒適）
    segment_decisions: list[SegmentDecision]
    snapshots: list[EnvironmentalSnapshot]
    global_limitations: list[str]
    created_at: datetime

class FeedbackRecord(BaseModel):
    feedback_id: str
    run_id: str
    itinerary_id: str
    segment_id: str
    user_id: str
    submitted_at: datetime
    perceived_weather_match: int              # 1–5
    perceived_air_quality_match: int          # 1–5
    recommendation_usefulness: int            # 1–5
    comfort_feedback: Literal["too_hot", "too_cold", "rain_gear_unnecessary", "accurate", "other"] = "accurate"
    free_text: str | None = None

class PreferenceUpdateCandidate(BaseModel):
    candidate_id: str
    user_id: str
    preference_key: Literal[
        "rain_tolerance",
        "sun_protection_priority",
        "air_quality_alert_sensitivity",
        "thermal_preference",
    ]
    current_value: str
    proposed_value: str
    reason: str
    evidence_summary: str
    status: Literal["pending-confirmation", "accepted", "rejected"] = "pending-confirmation"
    created_at: datetime
    resolved_at: datetime | None = None
```

### 4.3 SQLite 資料表設計

1. `user_profiles`：`user_id` (PK), `display_name`, `preferences_json`, `confirmed_preference_version`, `created_at`, `updated_at`
2. `itinerary_runs`：`run_id` (PK), `itinerary_id`, `user_id`, `preference_version`, `rule_version`, `segments_json`, `snapshots_json`, `recommendation_json`, `explanation_json`, `created_at`（**不可變歷史快照**）
3. `feedback_records`：`feedback_id` (PK), `run_id`, `itinerary_id`, `segment_id`, `user_id`, `payload_json`, `submitted_at`
4. `preference_update_candidates`：`candidate_id` (PK), `user_id`, `preference_key`, `proposed_value`, `payload_json`, `status`, `created_at`, `resolved_at`
5. `api_cache`：`cache_key` (PK), `source`, `payload_json`, `fetched_at`, `expires_at`（用於減少重複呼叫 CWA/MOENV）

---

## 5. 模組介面設計與核心規則設計

### 5.1 模組介面定義（Python Signatures & Protocols）

- **M2 (`parsing/itinerary_parser.py`)**
  - `validate_form_segment(raw: dict) -> DraftItinerarySegment`
  - `parse_natural_language(text: str, reference_date: date, llm_client: LLMClient) -> list[DraftItinerarySegment]`
- **M3 (`normalization/taiwan_geo.py`)**
  - `normalize_segment(draft: DraftItinerarySegment, itinerary_id: str) -> ItinerarySegment`（若地名非臺灣或無法對照 `taiwan_townships.json`，拋出明確 `LocationOutOfScopeError`）
- **M4 (`storage/repository.py`)**
  - `get_or_create_user(...) -> UserProfile`
  - `update_preferences(user_id: str, new_prefs: ExplicitPreferences) -> UserProfile`（自動遞增版本號）
  - `save_trip_run(segments, recommendation, explanation) -> str`
  - `get_trip_run(run_id: str) -> TripRunRecord`
- **M5 (`clients/`)**
  - `CWAClient.fetch_township_forecast(county: str, township: str) -> RawCWAResponse`
  - `MOENVClient.fetch_realtime_stations() -> list[RawMOENVStation]`
  - `MOENVClient.fetch_area_forecasts() -> list[RawMOENVForecast]`
- **M6 (`alignment/quality_aligner.py`)**
  - `align_and_assess(segment: ItinerarySegment, cwa_raw, moenv_stations, moenv_forecasts, now: datetime) -> EnvironmentalSnapshot`
  - 內含 Haversine 距離計算、時效檢核（預設：CWA 預報 `publishedAt` > 12h 標 `stale`；MOENV 即時測站 `publishtime` > 2h 標 `stale`；最近測站距離 > 15 km 標 `spatially-coarse`；`AQF_P_01` 空品區預報預設加註空品區層級代表性限制與 `spatially-coarse` 提示說明）。
- **M7 & M8 (`rules/engine.py`, `rules/aggregator.py`)**
  - `RuleEngine.evaluate(segment: ItinerarySegment, snapshot: EnvironmentalSnapshot, profile: UserProfile) -> SegmentDecision`
  - `TripAggregator.aggregate(run_id: str, itinerary_id: str, profile: UserProfile, decisions: list[SegmentDecision], snapshots: list[EnvironmentalSnapshot]) -> TripRecommendation`
- **M9 (`llm/explainer.py`, `llm/verifier.py`)**
  - `Explainer.summarize(recommendation: TripRecommendation) -> ExplanationResult`
  - `Explainer.answer_why(recommendation: TripRecommendation, question: str) -> ExplanationResult`
  - `FidelityVerifier.verify(text: str, recommendation: TripRecommendation) -> VerificationResult`
    - 驗證規則：(1) 提及之關鍵數值（溫度、降雨機率、UVI、AQI）必須存在於 `snapshots` 中；(2) 所有 `is_mandatory_health=True` 的警示類別與關鍵建議不得遺漏；(3) 若有 `QualityFlag` 或 `limitations`，解釋中不可宣稱資料完整或把 `AQF_P_01` 說成單站即時觀測；(4) 若失敗則回傳 `is_fallback=True` 並由 `M10` 改渲染結構化文字模板。
- **M10 (`presentation/presenter.py`)**
  - `build_three_layer_view(recommendation: TripRecommendation, explanation: ExplanationResult) -> ThreeLayerPresentation`
- **M11 (`feedback/analyzer.py`)**
  - `submit_feedback(record: FeedbackRecord) -> list[PreferenceUpdateCandidate]`（例如：連續 2 次以上於非極端天氣回饋相同舒適不適方向如 `too_cold` 且現行偏好為 `balanced`，才產生 `cold_sensitive` 更新候選；**絕不**針對健康防護類警示產生關閉候選）
  - `resolve_candidate(candidate_id: str, accept: bool) -> UserProfile | None`

### 5.2 MVP 領域規則初版門檻表（`rules/thresholds.py`, `ruleVersion = "v1.0-mvp"`）

> 針對 `DESIGN.md` §12 標記為 `TBD` 之規則門檻，本 MVP 依官方公開標準訂定可追溯初版（所有門檻皆集中管理於 `thresholds.py` 以利調參）：

| 規則面向 | 官方依據與基礎門檻 | 個人偏好 / 活動暴露調整邏輯 | 安全保護邊界 |
|---|---|---|---|
| **降雨準備** (`RAIN_*`) | CWA 降雨機率定義：PoP $\ge 70\%$（高機率建議必帶雨具）、$30\% \le \text{PoP} < 70\%$（視情境提醒） | `rain_tolerance == "averse"` 或 `high` 戶外暴露時門檻下修至 $\ge 30\%$；`tolerant` 且 `low` 暴露時上修至 $\ge 50\%$（但不取消 $\ge 70\%$ 高機率提醒） | 保留原始 `PoP%` 與預報時段，避免「一定會下雨」的確定用語 |
| **紫外線防護** (`UV_*`) | WHO / CWA UVI 分級：$\ge 8$（過量/危險級 → `critical_health`）、$6\text{–}7$（高量級 → `standard_protection`）、$3\text{–}5$（中量級 → 建議防曬） | `sun_protection_priority == "high"` 時於 UVI $\ge 3$ 即提升為重要防曬提醒；`low` 可將中量級降為低優先，但**不可移除 UVI $\ge 6$ 以上官方防曬警示** | UVI $\ge 6$（高量級以上）標記 `is_mandatory_health=True` |
| **空品防護** (`AQ_*`) | MOENV AQI 分級 + 污染物區分：<br>• AQI $> 150$：所有族群不健康（`critical_health`）<br>• AQI $101\text{–}150$：敏感族群不健康（`critical_health`）<br>• AQI $51\text{–}100$：普通級<br>**污染物差異化**：<br>• `PM2.5` / `PM10` 主導 → 建議配戴醫療/防護口罩、減少戶外滯留<br>• `O3` 主導 → **提示一般外科口罩無法過濾臭氧**，建議避開午後高溫強日照戶外劇烈運動並減少戶外活動 | `air_quality_alert_sensitivity == "high"` 時，於 AQI $\ge 51$ 即發出「普通級敏感族群留意」提醒 | AQI $> 100$ 必為 `is_mandatory_health=True`，任何個人偏好與回饋皆不得刪除 |
| **冷熱舒適** (`THERMAL_*`) | 溫度 / 濕度 / 體感綜合：<br>• 寒冷：$\le 16^\circ\text{C}$<br>• 偏涼：$17\text{–}20^\circ\text{C}$<br>• 悶熱：$\ge 30^\circ\text{C}$ 或（$\ge 28^\circ\text{C}$ 且濕度 $\ge 75\%$）<br>• 高溫風險：$\ge 35^\circ\text{C}$（`critical_health` 補水防中暑） | `cold_sensitive` 將偏涼門檻調為 $\le 22^\circ\text{C}$；`heat_sensitive` 將悶熱門檻調為 $\ge 27^\circ\text{C}$；僅調整舒適提醒（`comfort`）與排序 | $\ge 35^\circ\text{C}$ 酷熱防中暑或 $\le 10^\circ\text{C}$ 低溫保健屬安全邊界，不可被關閉 |
| **資料品質降級** (`QUALITY_*`) | 檢查 `EnvironmentalSnapshot.quality_flags` | 若某面向標記 `missing` 或 `unavailable`，**停用**該面向規則並輸出 `limitation_notice`；若標記 `stale` 或 `spatially-coarse`，保留提醒但附帶「資料過期／空間粒度粗略」警語 | 絕不以 LLM 或預設值補齊缺漏數據 |

---

## 6. 分階段開發與測試策略

為避免一次生成大量難以除錯的程式碼，將開發拆分為 **7 個漸進式階段（Phase 0 至 Phase 6）**，每個階段均可獨立執行 `pytest` 驗證通過後再往下推進：

| 階段 | 主題 | 涵蓋模組 | 獨立可驗證目標 |
|---|---|---|---|
| **Phase 0** | 專案骨架、設定與核心模型＋SQLite 儲存層 | `config`, `models`, `M4 (storage)` | 資料表建立、Pydantic 序列化、偏好版本遞增與不可變快照存取測試通過。 |
| **Phase 1** | 行程解析與臺灣地點/時段標準化 | `M2 (parsing)`, `M3 (normalization)` | 靜態臺灣 368 鄉鎮與空品區映射表完成；表單驗證、NL 解析確認閘門與非臺灣地點拒絕測試通過。 |
| **Phase 2** | CWA / MOENV API 串接與資料品質對齊 | `M5 (clients)`, `M6 (alignment)` | Offline Fixtures + Live API Probe 驗證欄位映射；時空切換（即時測站 vs `AQF_P_01` vs 超出範圍）與 4 種品質旗標測試通過。 |
| **Phase 3** | 確定性規則引擎與跨站彙整器 | `M7 (rules)`, `M8 (aggregator)` | 相同數據 100% 重現、PM2.5 vs O3 差異化建議、安全優先序不可覆寫與跨站合併測試通過。 |
| **Phase 4** | LLM 證據解釋、忠實度驗證與三層 Presenter | `M9 (llm)`, `M10 (presentation)` | LLM 摘要與「問為什麼」追問實作；數值竄改/遺漏/逾時自動退回結構化結果測試通過。 |
| **Phase 5** | Streamlit Web UI 與行後回饋閉環 | `M1 (app)`, `M11 (feedback)` | 完整 3 頁式可操作 Web App 上線；端到端行程查詢、行後問卷與待確認偏好候選接受/拒絕流程驗證通過。 |
| **Phase 6** | 【後續擴充】Baseline A/B/Proposed 評估套件與進階功能 | `evaluation/`, 擴充項目 | 6 大測試情境批次對照跑批、評估報表匯出及延伸功能（警特報/地圖等）。 |
