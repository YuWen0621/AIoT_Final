# 需求規格與設計差異分析（REQUIREMENTS）

> 本文件彙整並比對 `reference/group-design/` 與 `reference/research-design/` 兩份既有專題設計，將研究規格轉化為可實作、可展示之 **個人化天氣助理（Personalized Weather Assistant）Web App MVP** 需求規格。  
> **保護原則**：所有 `reference/` 原始研究文件均保持原樣不予修改；未經確認之實作細節與決策已於「差異與衝突處置」明確記錄。

---

## 1. 既有設計文件盤點與比對範圍

| 來源目錄 | 關鍵檔案 | 角色定位 |
|---|---|---|
| `reference/group-design/` | `README.md` (828 行), `DESIGN.md` (278 行) | 小組共同專題提案：涵蓋研究動機、文獻回顧、5 核心思維、3 專業爭論、10 深度問答、11 模組設計、Algorithm 1 偽代碼與風險決策公式。 |
| `reference/research-design/` | `README.md`, `DESIGN.md` (278 行，與 `group-design/DESIGN.md` 完全一致), `PROPOSAL_REFACTOR.md`, `openspec/changes/personalized-weather-assistant/*` | 研究重構與 OpenSpec 契約版：將 `DESIGN.md` 轉為 6 份嚴格 `spec.md`、`proposal.md`、`design.md` 與 `tasks.md`；明確排除資訊圖表內未驗證數字並將未定實作項目標記 `TBD`。 |

---

## 2. 兩份專題設計的共同需求與核心原則

兩份設計在核心問題與系統邊界上高度一致，均要求實作以下共同規範：

1. **官方資料優先（Data Grounding）**：整合臺灣中央氣象署（CWA）天氣預報與環境部（MOENV）空氣品質資料，系統**不自行預測或修改**官方天氣與空品數值。
2. **多站行程分段與彙整（Per-Segment Evaluation & Cross-Stop Aggregation）**：支援臺灣境內多站停留行程（地點、起訖時間、活動型態、戶外暴露程度），**逐站獨立取數與規則判斷**，再合併去重為全行程建議；明確**不分析站點間的移動路徑（Routing）**。
3. **混合式架構與責任分離（Deterministic Rules + Bounded LLM）**：
   - 規則決策引擎負責降雨、紫外線、空品、冷熱舒適及資料品質降級判斷，每項建議須附 `ruleId` 與結構化證據（`evidence`）。
   - LLM 僅負責自然語言行程補充解析（含歧義確認）與基於結構化紀錄的摘要/「為什麼」追問解釋，**禁止** LLM 執行數值門檻判斷、補造缺失數值或變更風險等級。
4. **健康防護與舒適偏好分離（Safety Over Comfort）**：使用者偏好（`UserProfile`）可調整舒適提醒門檻或呈現排序，但**不得刪除或關閉**官方健康防護提醒。
5. **資料品質旗標與不確定性呈現（Quality Flags & Uncertainty）**：必須區分「即時測站觀測值」與「空品區日預報」，不可將目前觀測當作未來預報；遇缺漏、過期、空間粗略或無預報時須標示 `missing`、`stale`、`spatially-coarse`、`unavailable` 並限制判定。
6. **三層式結果呈現與失敗退回（3-Layer Presentation & Fallback）**：(1) 主要行動建議 → (2) 簡短因果理由 → (3) 官方資料來源、發布時間、有效時段與資料限制；LLM 失敗或驗證不一致時直接呈現結構化決策。
7. **受控的個人化與資料分離儲存**：明確偏好、行程/決策快照、行後回饋與待確認偏好更新候選（`PreferenceUpdateCandidate`）須分開管理；偏好更新須經使用者明確確認後才建立新版本。

---

## 3. 兩份規格之差異與可能衝突（明確處置方案）

以下列出比對 `group-design` 與 `research-design`（含 OpenSpec 與 `PROPOSAL_REFACTOR.md`）後發現之差異與潛在衝突，並提出 MVP 建議採用方案：

| 編號 | 項目 | `group-design` 規格描述 | `research-design` / OpenSpec 規格描述 | 衝突 / 差異性質 | **建議採用方案（MVP 決策）** |
|---|---|---|---|---|---|
| **C1** | **數值門檻與資訊圖表指標** | `README.md` 概念較開放；附帶之架構/資訊圖表曾出現部分例示性門檻（如 `>70%`、`UVI >= 8` 等樣板/圖表文字）。 | `PROPOSAL_REFACTOR.md` 明確指出資訊圖表內含非本案定案或樣板殘留數字（如 `500 筆台式料理標註`、`>70%`、`UVI >= 8`），`DESIGN.md` §7.1/§12 與 OpenSpec 將具體數值門檻列為 `TBD`。 | **直接衝突**：不可直接照抄資訊圖表數字，但實作規則引擎需要明確數值門檻。 | **採用官方公開指引對應之設定檔門檻**：不採用圖表樣板數字，改以可組態 YAML/JSON 規則表定義版本化門檻（對應 CWA 降雨機率分級、WHO/CWA UVI $\ge 3$ 防護與 $\ge 6/\ge 8$ 分級、MOENV AQI `100/150` 與主要污染物差異），並註明為 `v1.0-mvp` 初版門檻以利後續實驗調校。 |
| **C2** | **CWA 資料範圍（警特報與每日雨量）** | `group-design/README.md` §2.2 提及每日雨量網站、`research-design/README.md` 簡述包含「雨量、紫外線、警特報」。 | `DESIGN.md` §5.1 與 OpenSpec `environmental-data-and-quality` 僅規範 CWA 天氣預報（氣溫、相對濕度、降雨機率、紫外線、天氣描述），未將警特報（`W-C0033`）或雨量觀測列為強制項目。 | **範圍不一致**：MVP 若同時接多支 CWA 觀察/警特報 API 會提高對齊與除錯複雜度。 | **MVP 優先實作鄉鎮預報＋紫外線，警特報列為擴充**：MVP 使用 CWA `F-D0047-089`（3天逐3小時：氣溫、濕度、3h降雨機率、天氣描述）與 `F-D0047-091`（1週預報：補齊 `紫外線指數`）；警特報（`W-C0033-001/002`）列為 Post-MVP 擴充功能。 |
| **C3** | **降雨帶傘決策模型（預期成本公式 vs 門檻規則）** | `group-design/README.md` §四 Q1.3 提出效用公式 $p \times rL > C$ 說明雨具攜帶權衡。 | `DESIGN.md` §7.1 與 OpenSpec `rule-decision-and-aggregation` 描述為「考量降雨預報、預報時段、戶外暴露與 `rainTolerance` 的確定性規則」。 | **實作深度差異**：公式中的 $L$、$r$、$C$ 並無實證量化單位。 | **將偏好映射為門檻偏移量，保留效用概念於說明**：在規則引擎中以明確、可重現的「基本 PoP 門檻 $\pm$ `rainTolerance` 與 `outdoorExposureLevel` 調整值」實作，避免憑空假設貨幣化/抽象係數 $L, C$；並於規則文件註記其對應 Q1.3 風險代價權衡思想。 |
| **C4** | **熱舒適指標（UTCI vs 體感溫度/溫濕度組合）** | `group-design/README.md` 文獻回顧與 §3.4 提及「結合 UTCI 或體感溫度」。 | `DESIGN.md` §6 與 §7.1 僅記錄 `temperature`、`humidity`，規則敘述為「考量溫度、濕度、活動與個人偏冷／偏熱傾向」，未強制要求風速與平均輻射溫度 $T_{mrt}$ 來算完整 UTCI。 | **指標可取得性衝突**：CWA 鄉鎮預報缺乏計算嚴格 UTCI 所需的太陽輻射/平均輻射溫度（$T_{mrt}$），僅有溫度、濕度、風速與體感溫度（`AT`）。 | **MVP 採用溫度＋相對濕度（並可選讀 CWA `體感溫度` / 計算簡易熱指數）**：不在無輻射資料時偽造 UTCI；於文件與資料限制中誠實標註使用溫度/濕度與活動強度進行冷熱舒適判定，完整 UTCI 估算留待後續研究擴充。 |
| **C5** | **LLM 角色範圍（「天氣主播互動對話」vs「結構化工具＋三層呈現」）** | `group-design/README.md` 主題稱為「個人化天氣主播」，偏向對話式主播體驗。 | `research-design`（OpenSpec）極度強調表單/結構化輸入優先、NL 補充須二次確認、且 LLM 解釋失敗須直接退回結構化結果。 | **互動重心差異**：純聊天介面不易嚴格驗證欄位與強制確認，且容易讓 LLM 越權。 | **採用「表單為主 + 自然語言補充解析 + 結構化三層結果與『問為什麼』追問欄」**：以清晰表單確保 100% 欄位合法性，同時提供「自然語言一鍵填入行程（需使用者確認）」與「AI 主播摘要＋追問區（可一鍵切換/退回結構化檢視）」，兼顧展示亮點與 OpenSpec 護欄。 |
| **C6** | **評估實驗（Baseline A/B/Proposed）在 Web App 中的位置** | `group-design` 與 `research-design` 均把三組比較實驗與 6 大測試情境視為研究必要驗證項目。 | OpenSpec `evaluation-protocol` 定義嚴格比較協議，但 Web App 使用者主要需要單一可用的「Proposed」助理。 | **產品定位 vs 研究需求差異**：一般終端使用者不需要切換 Baseline A/B，但專題展示與驗收需要對照驗證。 | **將「對照組檢視／評估跑批（Evaluation Runner）」獨立為研究測試模式與 CLI/分頁**：App 主流程預設為 Proposed 模式；另提供獨立的 `evaluation` 模組（及可選的「研究對照檢視」分頁或腳本）執行 Baseline A / Baseline B / Proposed 並產出評估報告。 |
| **C7** | **使用者帳號與驗證機制** | `DESIGN.md` 模組 4 為「帳號、偏好與記憶管理」，提及 `userId`。 | `DESIGN.md` §12 與 OpenSpec `design.md` 將「帳號驗證與資料保存政策」標記 `TBD`。 | **實作複雜度差異**：MVP 若建置完整 OAuth/JWT 註冊登入系統會大幅拖慢開發。 | **MVP 採用輕量級「本機使用者切換／匿名 Session + User ID」**：支援建立/選擇多個測試使用者檔案（如「怕冷通勤族」、「高敏感過敏族」、「預設使用者」），資料寫入 SQLite `user_profiles`；正式密碼驗證留待 Post-MVP。 |

---

## 4. 功能需求分級：MVP 必要功能 vs 後續擴充功能

### 4.1 MVP 必要功能（Phase 1–5 完成後即可操作展示）

| 編號 | 功能項目 | 對應模組 | 規格重點 |
|---|---|---|---|
| **MVP-01** | 多站行程建立與表單驗證 | M1, M2 | 支援新增/編輯/刪除多站停留點；必填地點、日期、起訖時間、活動型態、戶外暴露程度；缺漏或無效時間即時阻擋並提示修正。 |
| **MVP-02** | 自然語言行程補充解析（含確認閘門） | M2 | 使用者可貼上文字（例如：「明天早上在臺中市南區步行上課，下午去彰化市戶外活動」），由 LLM 解析成草稿並明確標示不確定欄位，經使用者確認後才寫入行程。 |
| **MVP-03** | 臺灣地點、鄉鎮與空品區標準化 | M3 | 內建臺灣 22 縣市 / 368 鄉鎮市區對照表與座標中心點及對應 MOENV 10 大空品區映射；拒絕非臺灣地點或無法解析地名；不計算站間移動路徑。 |
| **MVP-04** | 使用者明確偏好管理與版本化 | M4 | 提供 `UserProfile`（`rainTolerance`、`sunProtectionPriority`、`airQualityAlertSensitivity`、`thermalPreference`）檢視、修改與重設；每次修改遞增 `confirmedPreferenceVersion`。 |
| **MVP-05** | CWA 天氣預報與 MOENV 空品資料擷取 | M5 | 整合 CWA 鄉鎮預報（`F-D0047-089` + `F-D0047-091`）與 MOENV 即時測站（`AQX_P_432`）及隔日預報（`AQF_P_01`）；保留 `publishedAt`、`fetchedAt` 等 metadata；內建快取與離線 Fixture 模式。 |
| **MVP-06** | 時空對齊與資料品質檢查 | M6 | 依行程時段自動路由「當前→最近可用測站」、「隔日預報涵蓋→空品區預報」、「超出預報→`unavailable`」；計算測站距離與新鮮度，賦予 `missing`、`stale`、`spatially-coarse`、`unavailable` 旗標。 |
| **MVP-07** | 版本化確定性規則決策引擎 | M7 | 實作降雨、UV、空品（**必須區分相同 AQI 下不同 `majorPollutant` 如 PM2.5 vs O3**）、冷熱舒適與品質降級規則；每筆 `SegmentDecision` 附帶 `ruleId`、輸入證據與 `limitations`；強制健康防護高於舒適偏好。 |
| **MVP-08** | 跨站行程建議彙整器 | M8 | 合併多站重複提醒、依重要性排序（重要防護優先於舒適提醒），並保留每條建議對應的站點、時段與證據。 |
| **MVP-09** | 證據綁定之 LLM 解釋、忠實度檢查與退回機制 | M9 | 產生易讀摘要並支援「為什麼這樣建議？」追問；內建數值/警示/限制比對器（Fidelity Verifier），若 LLM 逾時、編造數值或遺漏重要提醒則強制退回結構化輸出。 |
| **MVP-10** | 三層式結果呈現介面 | M10 | 依序呈現：(1) 全行程與各站主要行動建議、(2) 簡短原因與個人化因素、(3) 可展開檢視的原始官方數據、測站距離/空品區、發布時間與品質限制。 |
| **MVP-11** | 行程快照保存、行後回饋與待確認偏好候選 | M4, M11 | 完整保存每次執行的 `ItinerarySegment`、`EnvironmentalSnapshot`、`SegmentDecision` 與 `confirmedPreferenceVersion`；支援提交 `FeedbackRecord`、依規則產生 `PreferenceUpdateCandidate` 並由使用者點選「接受/拒絕」。 |

### 4.2 後續擴充功能（Post-MVP / Phase 6 及未來迭代）

| 編號 | 擴充項目 | 說明 |
|---|---|---|
| **EXT-01** | Baseline A / B / Proposed 自動化比較評估套件與研究儀表板 | 依 OpenSpec `evaluation-protocol` 實作 6 大測試情境批次執行器、多輪 LLM 變異性統計及指標匯出（CSV/JSON）。 |
| **EXT-02** | CWA 鄉鎮天氣警特報整合（`W-C0033-001` / `002`） | 將豪大雨、高溫特報或強風特報納入高優先級健康安全警示。 |
| **EXT-03** | 精細地理編碼（Geocoding）與互動式地圖呈現 | 整合道路/地標查詢（如 TGOS 或 Nominatim 限臺灣範圍）與地圖顯示行程站點及最近空品測站位置。 |
| **EXT-04** | 進階熱舒適模型（如戶外 UTCI 近似估算） | 在取得風速與雲量/日照參數後，提供更精細的熱壓力分級。 |
| **EXT-05** | 正式帳號驗證（Authentication）與多租戶資料治理 | 支援帳號密碼/OAuth 登入、資料保留期限設定與匯出/刪除個人資料。 |

---

## 5. 非功能性需求與安全護欄

1. **可重現性（Reproducibility）**：給定相同的 `ItinerarySegment`、`EnvironmentalSnapshot`、`UserProfile`（含 `confirmedPreferenceVersion`）與規則版本（`ruleVersion`），規則引擎輸出必須 **100% 確定且一致**。
2. **安全優先（Safety Precedence）**：當 `aqi > 100`、`uvIndex >= 6` 或存在高強度環境風險時，即使使用者將敏感度設為最低或曾經回饋「無不適」，系統仍不可隱藏該健康防護提醒。
3. **不確定性透明（Zero Hallucination on Missing Data）**：禁止任何模組用「目前 AQI」填補「後天預報」，亦禁止用 LLM 文字猜測缺漏欄位；無法對齊時必須誠實輸出限制。
4. **可測試性與離線開發能力**：所有外部 API（CWA、MOENV、LLM）皆透過 Adapter 介面注入，支援讀取本地 JSON Fixtures 進行離線單元與整合測試，不因 API Key 暫缺或網路波動阻斷開發。

---

## 6. 中央氣象署（CWA）與環境部（MOENV）API 規格確認

> 以下端點與欄位名稱係依據官方開放資料平臺最新規範查核整理；實作 Phase 2 時仍須執行一次即時連線探測（Connectivity Smoke Test）以確認該環境下回傳 JSON 結構與大小寫細節。

### 6.1 中央氣象署（CWA）開放資料平臺

- **平臺網址**：[https://opendata.cwa.gov.tw/](https://opendata.cwa.gov.tw/)
- **API Key（授權碼）取得方式**：註冊/登入會員 → 右上角「會員資訊」→「API 授權碼」→ 取得 `CWA-XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX`（舊版可能為 `CWB-...`）。
- **認證方式**：Query Parameter `Authorization=<CWA_API_KEY>`。
- **使用資料集與重要實務差異**：

| 資料集代碼 | 資料集名稱 | 時間尺度 | 涵蓋關鍵欄位（`ElementName`） | MVP 用途與注意事項 |
|---|---|---|---|---|
| **`F-D0047-089`** | 臺灣各鄉鎮市區未來 3 天天氣預報 | 逐 3 小時（未來 72 小時） | `溫度`、`相對濕度`、`3小時降雨機率`、`天氣現象`、`天氣預報綜合描述`、`體感溫度`、`風速` | **主要預報來源（近 3 天行程）**。⚠️ **注意**：此資料集**不包含**「紫外線指數」。 |
| **`F-D0047-091`** | 臺灣各鄉鎮市區未來 1 週天氣預報 | 逐 12 小時（未來 7 天） | `平均溫度`、`平均相對濕度`、`12小時降雨機率`、`紫外線指數`、`紫外線曝曬級數`、`天氣現象` | **紫外線指數來源 + 第 4–7 天行程預報**。⚠️ **注意**：若使用 `ElementName` 篩選，須注意 3 天與 1 週之要素中文名稱差異（例如 `溫度` vs `平均溫度`、`3小時降雨機率` vs `12小時降雨機率`）。 |

- **請求範例**：
  ```text
  https://opendata.cwa.gov.tw/api/v1/rest/datastore/F-D0047-089?Authorization={CWA_API_KEY}&LocationName={縣市或鄉鎮}&format=JSON
  https://opendata.cwa.gov.tw/api/v1/rest/datastore/F-D0047-091?Authorization={CWA_API_KEY}&LocationName={縣市}&ElementName=紫外線指數,紫外線曝曬級數,平均溫度,平均相對濕度,12小時降雨機率,天氣現象&format=JSON
  ```
- **API 版本遷移提醒**：CWA REST API 近年改採 PascalCase 結構（如 `LocationName`、`ElementName`、`WeatherElement`、`Time`、`ElementValue`），實作 Parser 時應撰寫相容抽取層（同時比對官方實際回傳鍵名）並記錄 `IssueTime` / `UpdateTime` 作為 `publishedAt`。

### 6.2 環境部（MOENV）環境資料開放平臺

- **平臺網址**：[https://data.moenv.gov.tw/](https://data.moenv.gov.tw/)
- **API Key 取得方式**：至平臺註冊帳號後系統發送專屬 `api_key`。
- **認證方式**：Query Parameter `api_key=<MOENV_API_KEY>`。
- **使用資料集與欄位**：

| 資料集代碼 | 資料集名稱 | 更新頻率 / 尺度 | 必須擷取欄位 | MVP 用途與對應規則 |
|---|---|---|---|---|
| **`AQX_P_432`** | 空氣品質指標（AQI）即時資料 | 每小時更新；測站點位層級 | `SiteId`, `SiteName`, `County`, `AQI`, `Pollutant`, `Status`, `PM2.5`, `PM2.5_AVG`, `PM10`, `PM10_AVG`, `O3`, `O3_8hr`, `SO2`, `CO`, `NO2`, `publishtime`, `Latitude`, `Longitude` | **當前／進行中行程段使用**。以行程座標計算最近可用測站距離（km）；若 `AQI` 或 `Pollutant` 缺失或 `publishtime` 過期（如 > 2 小時）則標記 `missing` / `stale`；若最近測站過遠（如 > 15 km）標記 `spatially-coarse`。 |
| **`AQF_P_01`** | 空氣品質預報資料 | 每日更新；空品區與日期/時段層級 | `Area`, `AQI`, `MajorPollutant`, `MinorPollutant`, `MinorPollutantAQI`, `ForecastDate`, `TimePeriod`, `PublishTime`, `Content` | **官方預報涵蓋之未來行程段使用**（對照臺灣 10 大空品區：北部、竹苗、中部、雲嘉南、高屏、宜蘭、花東、馬祖、金門、澎湖）。⚠️ 須於快照及介面標註為「空品區預報」，且本身具空間粗粒度特性（視需求加註空間代表性說明）。 |

- **請求範例**：
  ```text
  https://data.moenv.gov.tw/api/v2/AQX_P_432?api_key={MOENV_API_KEY}&limit=1000&format=json
  https://data.moenv.gov.tw/api/v2/AQF_P_01?api_key={MOENV_API_KEY}&limit=1000&format=json
  ```

### 6.3 API 金鑰與環境變數管理

所有金鑰均透過專案根目錄 `.env`（不進版控，僅提交 `.env.example`）或系統環境變數注入：
- `CWA_API_KEY`（必要：連線 CWA OpenData）
- `MOENV_API_KEY`（必要：連線 MOENV OpenData）
- `LLM_PROVIDER`（選用：`openai` / `gemini` / `mock`，預設可設為 `mock` 以便無 Key 也能展示結構化退回與測試）
- `LLM_API_KEY`（選用：啟用真實 LLM 解析與解釋時使用）
- `PWA_DATA_MODE`（`live` / `hybrid` / `mock`，預設 `hybrid`：優先快取與即時 API，測試或離線演示可強制切為 `mock`）
