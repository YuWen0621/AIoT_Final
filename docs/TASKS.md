# 開發任務清單與階段驗收標準（TASKS）

> 本文件將實作拆分爲可獨立開發與測試的階段（Phase 0–Phase 6）。  
> 狀態圖例：`[ ]` 待執行 ｜ `[-]` 進行中／部分完成（Mock 原型先行） ｜ `[x]` 已完成 ｜ `[!]` 受阻  
> **階段調整說明（2026-12-18）**：已完成消費者導向 **GUI/UI/UX 完整重構**（Soft Minimalism & Editorial Design System、三階段獨立流程「建立行程 → 確認行程 → 出門指南」、自訂向量天氣圖示、收合式「我的偏好」與「問問天氣助理」聊天介面），並移除 GUI 上的開發者除錯／模式切換介面；後端 11 模組、Live API、Gemini LLM 與 `Mock` 測試腳本均完整保留。SQLite 持久化、行後回饋閉環與 Baseline A/B/Proposed 研究對照實驗保留至下一階段接續完成。

---

## 階段總覽與依賴關係

```text
Phase 0 (骨架、模型已完成；SQLite 延後)
   ├──▶ Phase 1 (表單與臺灣標準化已完成；NL 解析延後)
   │       └──▶ Phase 2 (Mock 資料與時空對齊已完成；真實 CWA/MOENV API 延後)
   │               └──▶ Phase 3 (確定性規則與跨站彙整已完成)
   │                       └──▶ Phase 4 (Mock 解釋、忠實度驗證與三層 Presenter 已完成；真實 LLM API 延後)
   │                               └──▶ Phase 5 (Streamlit Web UI 核心頁面已完成；回饋閉環延後)
   │                                       └──▶ Phase 6 (研究對照評估與後續擴充)
```

---

## Phase 0：專案骨架、核心資料模型與儲存層（M4）

- **前置依賴**：無（起點）
- **對應 OpenSpec**：`tasks.md` 1.1, 5.1

| 任務編號 | 工作項目 | 對應檔案 | 驗收條件 | 狀態 |
|---|---|---|---|---|
| **P0-1** | 建立 Python 專案環境設定（`.gitignore`、`pyproject.toml`、`requirements.txt`、`.env.example`、`src/pwa/config.py`） | `.gitignore`, `pyproject.toml`, `requirements.txt`, `.env.example`, `src/pwa/config.py` | 可匯入 `pwa` 套件；缺少環境變數時自動載入安全預設值（`mock` 模式）。 | `[x]` |
| **P0-2** | 實作 6 大核心概念模型與輔助列舉（`UserProfile`, `ItinerarySegment`, `EnvironmentalSnapshot`, `SegmentDecision`, `TripRecommendation`, `FeedbackRecord`, `PreferenceUpdateCandidate`） | `src/pwa/models.py` | 所有模型皆通過 Pydantic v2 型別檢查，並於 `SourceMetadata` 強制標示 `is_mock`。 | `[x]` |
| **P0-3** | 實作記憶/Session 預設角色儲存（先行）；完整 SQLite 分離儲存層（`user_profiles`, `itinerary_runs`, `feedback_records`, `preference_update_candidates`, `api_cache`）留待下一階段 | `src/pwa/storage/memory_store.py`（已完成）；`database.py`, `repository.py`（待補） | `memory_store.py` 已通過偏好版本遞增測試；SQLite 持久化待下一階段補齊。 | `[-]` |

---

## Phase 1：行程解析與臺灣地點/時段標準化（M2, M3）

- **前置依賴**：Phase 0
- **對應 OpenSpec**：`tasks.md` 1.3, 2.1, 2.2, 2.3

| 任務編號 | 工作項目 | 對應檔案 | 驗收條件 | 狀態 |
|---|---|---|---|---|
| **P1-1** | 建置臺灣 22 縣市主要行政區、代表座標與 MOENV 10 大空品區對照資料集，並提供 CWA 官方 368 鄉鎮同步腳本 | `data/taiwan_locations.json`, `scripts/sync_cwa_townships.py` | 目前內建 52 筆涵蓋全臺 22 縣市代表行政區；填入 `CWA_API_KEY` 後執行同步腳本即可擴充為官方 368 鄉鎮市區。 | `[-]` |
| **P1-2** | 實作結構化表單欄位驗證器（地點、起訖時間、活動型態、戶外暴露度） | `src/pwa/parsing/itinerary_parser.py` | 缺少任一必填欄位或 `end_time <= start_time` 時阻擋並回傳明確錯誤列表，絕不猜測補值。 | `[x]` |
| **P1-3** | 實作自然語言行程補充解析（Google Gemini + 離線規則解析）與歧義確認閘門 | `src/pwa/parsing/itinerary_parser.py`, `app/streamlit_app.py` | 輸入模糊時間/地點時，`needs_confirmation=True` 且列出 `ambiguous_fields`，經可編輯草稿確認後才加入正式行程。 | `[x]` |
| **P1-4** | 實作臺灣地點標準化與非臺灣地點拒絕邏輯（排除站間移動路線分析） | `src/pwa/normalization/taiwan_geo.py` | `test_taiwan_normalization_and_rejection` 通過：驗證「台中市南區」正確解析、「日本東京新宿」被拒絕。 | `[x]` |

---

## Phase 2：官方 API 串接、時空對齊與品質控制（M5, M6）

- **前置依賴**：Phase 1
- **對應 OpenSpec**：`tasks.md` 1.2, 1.3, 3.1, 3.2, 3.3

| 任務編號 | 工作項目 | 對應檔案 | 驗收條件 | 狀態 |
|---|---|---|---|---|
| **P2-1** | 建置模擬資料提供器與 3 組一鍵示範情境（`mock_env_provider.py`）；真實 API JSON Fixtures 留待串接實測時補齊 | `src/pwa/clients/mock_env_provider.py` | 所有模擬資料皆強制標示 `is_mock=True` 並區隔「模擬展示資料」，絕不標示為官方即時 API。 | `[x]` |
| **P2-2** | 實作真實 `CWAClient`（`F-D0047-001~087` 鄉鎮預報與 `F-D0047-089`/`091` 備援及紫外線指數，含 TTL 快取與重試） | `src/pwa/clients/cwa_client.py`, `src/pwa/clients/cache.py`, `scripts/probe_live_apis.py` | 已實作解析與容錯重試並通過 `httpx.MockTransport` 整合測試；待使用者填入真實 `CWA_API_KEY` 後實測連線。 | `[-]` |
| **P2-3** | 實作真實 `MOENVClient`（`AQX_P_432` 即時測站與 `AQF_P_01` 空品區預報） | `src/pwa/clients/moenv_client.py`, `src/pwa/clients/cache.py` | 已實作解析、區間 AQI 保守上限與污染物正規化並通過整合測試；待使用者填入真實 `MOENV_API_KEY` 後實測連線。 | `[-]` |
| **P2-4** | 實作時空對齊與品質旗標引擎（即時測站 vs `AQF_P_01` vs 超出預報範圍；Haversine 距離與新鮮度檢查） | `src/pwa/alignment/quality_aligner.py` | `test_timeframe_switching_and_quality_flags` 通過：涵蓋當前測站、隔日 `AQF_P_01`、超出範圍 `unavailable`、過期 `stale`、遠距 `spatially-coarse` 與缺欄位 `missing`。 | `[x]` |

---

## Phase 3：確定性規則引擎與跨站行程彙整（M7, M8）

- **前置依賴**：Phase 2
- **對應 OpenSpec**：`tasks.md` 1.4, 4.1, 4.2, 4.3

| 任務編號 | 工作項目 | 對應檔案 | 驗收條件 | 狀態 |
|---|---|---|---|---|
| **P3-1** | 實作版本化門檻設定表與規則識別碼註冊表（`ruleVersion = "v1.0-mvp"`） | `src/pwa/rules/thresholds.py` | 所有降雨、UV、空品、冷熱門檻皆有明確 `ruleId` 與官方依據說明。 | `[x]` |
| **P3-2** | 實作規則決策引擎：降雨、UV、空品（**區分相同 AQI 下 `PM2.5` vs `O3` 之防護建議**）、冷熱舒適與品質降級 | `src/pwa/rules/engine.py` | `test_same_aqi_different_pollutants_produce_distinct_advice` 與確定性重現測試通過。 | `[x]` |
| **P3-3** | 強制執行「健康防護高於舒適偏好」保護機制 | `src/pwa/rules/engine.py` | `test_low_sensitivity_cannot_suppress_mandatory_health_alerts` 通過：低敏感度設定不可移除 UVI ≥ 6 與 AQI > 100 警示。 | `[x]` |
| **P3-4** | 實作跨站 `TripAggregator` 與端到端核心管線 `pipeline.py` | `src/pwa/rules/aggregator.py`, `src/pwa/pipeline.py` | 多站重複提醒正確合併去重並保留各站/時段/證據，防護提醒穩定排在舒適提醒之前。 | `[x]` |

---

## Phase 4：證據綁定 LLM 解釋、忠實度驗證與三層 Presenter（M9, M10）

- **前置依賴**：Phase 3
- **對應 OpenSpec**：`tasks.md` 1.5, 6.1, 6.2

| 任務編號 | 工作項目 | 對應檔案 | 驗收條件 | 狀態 |
|---|---|---|---|---|
| **P4-1** | 實作真實 `LLMClient`（支援 Google Gemini API、環境變數模型設定與 Mock/逾時/額度控制） | `src/pwa/clients/llm_client.py`, `src/pwa/config.py` | 支援 `LLM_MODEL` 設定、逾時/429 處理與無 Key 時優雅退回。 | `[x]` |
| **P4-2** | 實作證據綁定「個人化天氣主播」摘要與多輪行程問答器 | `src/pwa/llm/explainer.py` | 依當前行程 `evidence`、`limitations` 與個人偏好回覆，重新分析自動重置對話上下文。 | `[x]` |
| **P4-3** | 實作 `FidelityVerifier` 與結構化確定性退回（Deterministic Fallback） | `src/pwa/llm/verifier.py` | `test_fidelity_verifier_rejects_fabricated_aqi` 通過：篡改 AQI 或遺漏強制防護時攔截並退回。 | `[x]` |
| **P4-4** | 實作三層式結果呈現 ViewModel 組裝器 | `src/pwa/presentation/presenter.py` | 輸出明確區分 Layer 1（主要行動）、Layer 2（摘要/理由）、Layer 3（來源、時間、距離與限制）。 | `[x]` |

---

## Phase 5：Streamlit Web Application 與行後回饋閉環（M1, M11）

- **前置依賴**：Phase 4
- **對應 OpenSpec**：`tasks.md` 2.1, 5.2, 6.2

| 任務編號 | 工作項目 | 對應檔案 | 驗收條件 | 狀態 |
|---|---|---|---|---|
| **P5-1** | 實作行後回饋與待確認偏好候選分析器（不影響健康防護規則） | `src/pwa/feedback/stub.py`（已保留介面）；`analyzer.py`（待補） | 累積回饋產出 `pending-confirmation` 候選；未接受前不覆寫 `UserProfile`；不關閉防護規則。 | `[ ]` |
| **P5-2** | 完成消費者導向三階段 Streamlit Web UI 重構（Soft Minimalism & Editorial Design、空白首頁、確認閘門、三層出門指南、問問天氣助理、移除開發者介面） | `app/streamlit_app.py`, `app/components/recommendation_cards.py`, `.streamlit/config.toml` | 全流程 E2E `AppTest`（空白首頁 → NL 解析 → 補齊編輯 → 出門指南 → 多輪問答 → 修改重算）與 HTTP 探測皆通過。 | `[x]` |
| **P5-3** | 擴充「歷史紀錄重現檢視」與「行後問卷／候選偏好審核」頁面 | `app/pages/` | 可檢視 SQLite 歷史決策快照、提交問卷並接受/拒絕偏好更新候選。 | `[ ]` |
| **P5-4** | 補齊核心管線、CWA/MOENV 與 Gemini LLM / NL 整合自動化測試與 `README.md` 啟動指南 | `tests/test_prototype_pipeline.py`, `tests/test_live_clients_and_integration.py`, `tests/test_llm_gemini_and_nl.py`, `README.md` | `python -m unittest discover -s tests -p "test_*.py" -v` 全部通過。 | `[x]` |

---

## Phase 6：【後續擴充】研究對照評估與延伸功能

- **前置依賴**：Phase 5
- **對應 OpenSpec**：`tasks.md` 7.1, 7.2（與 `REQUIREMENTS.md` §4.2）

| 任務編號 | 工作項目 | 對應檔案 | 驗收條件 | 狀態 |
|---|---|---|---|---|
| **P6-1** | 實作 Baseline A（原始數據）與 Baseline B（固定規則＋模板）對照 Runner | `src/pwa/evaluation/baselines.py` | 三組（Baseline A / Baseline B / Proposed）接收完全相同的輸入。 | `[ ]` |
| **P6-2** | 實作 6 大測試情境批次評估腳本與多輪 LLM 變異性統計報告 | `src/pwa/evaluation/runner.py` | 產出涵蓋正確性、完整性、個人化、可理解性與系統性的評估報表。 | `[ ]` |
| **P6-3** | 擴充 CWA 天氣警特報（`W-C0033`）、自然語言解析確認閘門與地圖站點視覺化 | `src/pwa/clients/cwa_client.py`, `app/` | 高風險警特報併入 `critical_health`、NL 解析強制二次確認、地圖呈現站點與測站。 | `[ ]` |
