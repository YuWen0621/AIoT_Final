"""統一管理 Soft Minimalism & Nature-inspired 氣象主題向量 SVG 插圖與圖示。

所有 SVG 均為單行無縮排字串，避免 Streamlit CommonMark 解析誤判為程式碼區塊。
"""

from __future__ import annotations

# 品牌標誌：柔霧藍圓底 + 暖陽 + 蓬鬆白雲
BRAND_LOGO_SVG = (
    '<svg width="36" height="36" viewBox="0 0 36 36" fill="none" xmlns="http://www.w3.org/2000/svg">'
    '<circle cx="18" cy="18" r="17" fill="#E3EFF8"/>'
    '<circle cx="22.5" cy="13.5" r="5.2" fill="#F5CE74"/>'
    '<path d="M10.5 24.5H24.5C26.7 24.5 28.5 22.8 28.5 20.7C28.5 18.8 27 17.2 25.1 17'
    'C24.4 14.3 21.9 12.4 19 12.4C15.6 12.4 12.9 15 12.7 18.3'
    'C10.5 18.6 8.8 20.4 8.8 22.6C8.8 23.7 9.6 24.5 10.5 24.5Z" fill="#FFFFFF"/>'
    '<path d="M7.5 26.8C12 25.2 22 25.2 28.5 26.8" stroke="#99C2DC" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

# 首頁 Hero 氣象風景插圖：圓潤山丘、樹冠、暖陽與輕微漂浮雲朵
HERO_SCENE_SVG = (
    '<svg class="hero-scene-svg" viewBox="0 0 260 220" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="柔和晴朗與山丘氣象插圖">'
    '<circle cx="132" cy="108" r="88" fill="#DCEAF5"/>'
    '<g class="sun-glow">'
    '<circle cx="172" cy="68" r="24" fill="#F5CE74"/>'
    '<path d="M172 34V40M172 96V102M138 68H144M200 68H206M148 44L152.5 48.5M191.5 87.5L196 92M196 44L191.5 48.5M152.5 87.5L148 92" '
    'stroke="#E5B857" stroke-width="3.2" stroke-linecap="round"/>'
    '</g>'
    '<g class="cloud-float-a">'
    '<path d="M62 118H132C140.8 118 148 111 148 102.4C148 94.5 142 88 134.2 87.1'
    'C131.6 75.5 121.2 67 108.8 67C94.7 67 83.2 78.2 82.8 92.2'
    'C72.6 93.4 64.6 101.8 64.6 112.1C64.6 115.6 62 118 62 118Z" fill="#FFFFFF"/>'
    '</g>'
    '<g class="cloud-float-b">'
    '<path d="M138 136H198C204.6 136 210 130.7 210 124.2C210 118.2 205.5 113.3 199.6 112.6'
    'C197.6 103.8 189.8 97.4 180.5 97.4C169.8 97.4 161.2 105.9 160.9 116.5'
    'C153.2 117.4 147.2 123.8 147.2 131.5C147.2 134.1 138 136 138 136Z" fill="#F8FCFF"/>'
    '</g>'
    '<path d="M26 172C54 146 86 144 120 162C152 179 188 142 234 166V196H26V172Z" fill="#B2CEC1"/>'
    '<path d="M26 184C68 158 118 156 158 172C190 185 214 174 234 180V200H26V184Z" fill="#8AB2CA"/>'
    '<path d="M108 194C122 184 138 182 152 171" stroke="#FBF4E4" stroke-width="6.5" stroke-linecap="round"/>'
    '<path d="M56 168L70 144L84 168H56Z" fill="#7CA396"/>'
    '<rect x="68.5" y="168" width="3" height="12" rx="1.5" fill="#6F9488"/>'
    '<path d="M188 166L201 144L214 166H188Z" fill="#7CA396"/>'
    '<rect x="199.5" y="166" width="3" height="11" rx="1.5" fill="#6F9488"/>'
    '</svg>'
)

# 統一風格天氣圖示（第 2 層各站天氣卡片使用）
WEATHER_ICONS = {
    "sun": (
        '<svg width="46" height="46" viewBox="0 0 46 46" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="23" cy="23" r="21" fill="#FDF5E2"/>'
        '<circle cx="23" cy="23" r="8.5" fill="#F5CE74"/>'
        '<path d="M23 8.5V11.5M23 34.5V37.5M8.5 23H11.5M34.5 23H37.5M12.8 12.8L15 15M31 31L33.2 33.2M33.2 12.8L31 15M15 31L12.8 33.2" '
        'stroke="#E0B14E" stroke-width="2" stroke-linecap="round"/>'
        '</svg>'
    ),
    "partly_cloudy": (
        '<svg width="46" height="46" viewBox="0 0 46 46" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="23" cy="23" r="21" fill="#E6F0F8"/>'
        '<circle cx="27" cy="17" r="5.8" fill="#F5CE74"/>'
        '<path d="M12.5 29.5H28.5C31 29.5 33 27.6 33 25.2C33 23.1 31.3 21.3 29.2 21'
        'C28.4 18.1 25.7 16 22.5 16C18.8 16 15.8 18.9 15.6 22.5'
        'C13.2 22.9 11.4 24.9 11.4 27.3C11.4 28.6 12 29.5 12.5 29.5Z" fill="#FFFFFF"/>'
        '</svg>'
    ),
    "cloudy": (
        '<svg width="46" height="46" viewBox="0 0 46 46" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="23" cy="23" r="21" fill="#E6EFF6"/>'
        '<path d="M13 28.5H31C33.5 28.5 35.5 26.6 35.5 24.2C35.5 22.1 33.8 20.3 31.7 20'
        'C30.9 17.1 28.2 15 25 15C21.3 15 18.3 17.9 18.1 21.5'
        'C15.7 21.9 13.9 23.9 13.9 26.3C13.9 27.6 12.5 28.5 13 28.5Z" fill="#FFFFFF"/>'
        '<path d="M10.5 31.5H23.5C25.2 31.5 26.5 30.2 26.5 28.6C26.5 27.1 25.4 25.9 24 25.7'
        'C23.5 23.8 21.8 22.4 19.7 22.4C17.3 22.4 15.3 24.3 15.2 26.7'
        'C13.6 27 12.4 28.3 12.4 29.9C12.4 30.8 10 31.5 10.5 31.5Z" fill="#F4F9FD"/>'
        '</svg>'
    ),
    "rain": (
        '<svg width="46" height="46" viewBox="0 0 46 46" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="23" cy="23" r="21" fill="#E1EEF7"/>'
        '<path d="M13 25H30.5C32.7 25 34.5 23.2 34.5 21.1C34.5 19.1 33 17.5 31.1 17.2'
        'C30.4 14.6 28 12.7 25.2 12.7C22 12.7 19.4 15.2 19.3 18.3'
        'C17.3 18.7 15.8 20.3 15.8 22.3C15.8 23.8 12.5 25 13 25Z" fill="#FFFFFF"/>'
        '<path d="M17.5 29L16 33.5M23 29L21.5 33.5M28.5 29L27 33.5" stroke="#5B98C9" stroke-width="2.1" stroke-linecap="round"/>'
        '</svg>'
    ),
    "night": (
        '<svg width="46" height="46" viewBox="0 0 46 46" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="23" cy="23" r="21" fill="#E7EEF6"/>'
        '<path d="M28.5 27.5C23.8 27.5 20 23.7 20 19C20 16.8 20.8 14.8 22.2 13.3'
        'C17.6 13.9 14.1 17.9 14.1 22.7C14.1 27.9 18.4 32.2 23.6 32.2'
        'C27.7 32.2 31.2 29.5 32.5 25.8C31.3 26.9 30 27.5 28.5 27.5Z" fill="#6B93B8"/>'
        '<circle cx="30" cy="15" r="1.5" fill="#F5CE74"/>'
        '<circle cx="15" cy="14" r="1.1" fill="#9BBAD6"/>'
        '</svg>'
    ),
}

# 出門準備清單小型扁平向量圖示（雨傘、防曬瓶、口罩、衣物、資料提醒）
PREP_ICONS = {
    "rain": (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M4 12.5C4 8.08 7.58 4.5 12 4.5C16.42 4.5 20 8.08 20 12.5H4Z" fill="#B8D8EE" stroke="#3E7CB1" stroke-width="1.5" stroke-linejoin="round"/>'
        '<path d="M12 4.5V3M12 12.5V18.5C12 19.6 11.1 20.5 10 20.5C8.9 20.5 8 19.6 8 18.5" stroke="#3E7CB1" stroke-width="1.6" stroke-linecap="round"/>'
        '</svg>'
    ),
    "uv": (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<rect x="7" y="7.5" width="10" height="12.5" rx="3" fill="#FCE7B2" stroke="#B57214" stroke-width="1.5"/>'
        '<path d="M9.5 7.5V5.5C9.5 4.95 9.95 4.5 10.5 4.5H13.5C14.05 4.5 14.5 4.95 14.5 5.5V7.5" stroke="#B57214" stroke-width="1.5"/>'
        '<circle cx="12" cy="13.5" r="2.2" fill="#E5A93B"/>'
        '</svg>'
    ),
    "air_quality": (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M6.5 9.5C6.5 8.67 7.17 8 8 8H16C16.83 8 17.5 8.67 17.5 9.5V13.5C17.5 16 15.2 18 12 18C8.8 18 6.5 16 6.5 13.5V9.5Z" '
        'fill="#DCEAF7" stroke="#3E7CB1" stroke-width="1.5"/>'
        '<path d="M6.5 10.2C4.6 10.2 3.5 11.2 3.5 12.6C3.5 14 4.6 14.8 6.7 14.8M17.5 10.2C19.4 10.2 20.5 11.2 20.5 12.6C20.5 14 19.4 14.8 17.3 14.8" '
        'stroke="#5E8EB8" stroke-width="1.4" stroke-linecap="round"/>'
        '<path d="M9.5 12.2H14.5M9.5 14.4H14.5" stroke="#3E7CB1" stroke-width="1.3" stroke-linecap="round"/>'
        '</svg>'
    ),
    "thermal_comfort": (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M8.5 5.5L12 7.2L15.5 5.5L19.5 8.5L17.5 11.8L16 10.8V19H8V10.8L6.5 11.8L4.5 8.5L8.5 5.5Z" '
        'fill="#DDEEE4" stroke="#4D886B" stroke-width="1.5" stroke-linejoin="round"/>'
        '</svg>'
    ),
    "data_quality": (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="12" cy="12" r="8.5" fill="#EBF2F8" stroke="#5A7188" stroke-width="1.5"/>'
        '<path d="M12 11V15.8M12 8.2H12.01" stroke="#5A7188" stroke-width="1.8" stroke-linecap="round"/>'
        '</svg>'
    ),
}
