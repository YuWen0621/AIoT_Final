# 個人化天氣主播（Personalized Weather Assistant）

整合臺灣中央氣象署（CWA）氣象預報、環境部（MOENV）空氣品質資料與 Google Gemini 自然語言互動之個人化多站行前決策 Web Application。

> **部署架構**：正式網站預設採用即時官方資料（CWA + MOENV）與 Google Gemini；支援本機 `.env` 及雲端 Streamlit Secrets 讀取金鑰，多使用者透過各自獨立的 `st.session_state` 隔離行程、偏好與聊天紀錄。

---

## 主要功能

1. **建立行程**：以自然語言一句話輸入多站行程（支援臺灣時區 `Asia/Taipei` 今天／明天／後天／大後天），或手動建立／試用範例。
2. **確認行程**：檢視並編輯 AI 解析草稿（未指定時間與地點不自行捏造），支援首次直接確認，或於已有正式行程時選擇取代、追加或取消。
3. **三層式出門指南**：
   - **第一層｜出門指南**：「你的行前提醒」摘要＋視覺化出門準備清單（雨具、防曬、空品防護、衣物補水；重要健康提醒優先）。
   - **第二層｜各站天氣**：統一向量天氣圖示與各站氣溫、降雨機率、紫外線、空氣品質卡片。
   - **第三層｜詳細資訊（預設收合）**：完整環境數據、官方資料來源、有效時段、判斷原因與資料限制。
4. **問問天氣助理與個人偏好**：依行程提供快捷提問與多輪聊天問答；右上角「我的偏好」可即時調整雨具、防曬、空品與冷熱體感偏好。

---

## 環境變數與金鑰設定

正式網站預設為 **Live 官方資料 + Google Gemini**，需設定以下金鑰（未設定 `LLM_API_KEY` 時 AI 解釋與解析會安全退回確定性規則模式；缺少 CWA/MOENV 金鑰時會顯示友善服務提示）：

| 變數名稱 | 說明 | 必填性 |
|---|---|---|
| `CWA_API_KEY` | 中央氣象署氣象資料開放平臺授權碼（[申請連結](https://opendata.cwa.gov.tw/)） | Live 必要 |
| `MOENV_API_KEY` | 環境部環境資料開放平臺 API Key（[申請連結](https://data.moenv.gov.tw/)） | Live 必要 |
| `LLM_PROVIDER` | 語言模型供應商，正式環境設為 `gemini` | 建議設定 |
| `LLM_API_KEY` | Google AI Studio Gemini API Key | AI 功能必要 |
| `LLM_MODEL` | 選用，預設使用 `gemini-3.5-flash-lite` | 選用 |

---

## 本機啟動方式（Windows PowerShell）

1. 安裝執行套件：
   ```powershell
   pip install -r requirements.txt
   ```
2. 複製環境變數範本並填入實際金鑰（`.env` 已由 `.gitignore` 排除）：
   ```powershell
   Copy-Item .env.example .env
   ```
3. 啟動網站：
   ```powershell
   streamlit run app/streamlit_app.py
   ```
4. 執行自動化測試（不需外部網路或金鑰）：
   ```powershell
   python -m unittest discover -s tests -p "test_*.py" -v
   ```

---

## 部署至 Streamlit Community Cloud

1. 將專案推送至 GitHub Repository（`.gitignore` 已自動排除 `.env`、`.streamlit/secrets.toml`、虛擬環境、快取及原始參考目錄 `reference/`）。
2. 前往 [Streamlit Community Cloud](https://share.streamlit.io/) 建立新應用程式（New app）：
   - **Repository**：選擇您的 GitHub Repo 與分支
   - **Main file path**：填入 `app/streamlit_app.py`
   - **Python version**：建議選擇 `3.10` 或 `3.11`
3. 開啟 **Advanced settings → Secrets**，以 TOML 格式貼入金鑰：
   ```toml
   CWA_API_KEY = "您的中央氣象署授權碼"
   MOENV_API_KEY = "您的環境部API_KEY"
   LLM_PROVIDER = "gemini"
   LLM_API_KEY = "您的Google_Gemini_API_KEY"
   LLM_MODEL = "gemini-3.5-flash-lite"
   ```
4. 點擊 **Deploy!** 即可上線運行。
