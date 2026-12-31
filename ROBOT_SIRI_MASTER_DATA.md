# 🤖 රොබෝ සිරි (Robot Siri Live) — සම්පූර්ණ ඒකාබද්ධ දත්ත ගොනුව (Master Data File)

> [!IMPORTANT]
> **සිරිදේවි හෝටලය (Siridevi Hotel)** සඳහා මුල සිට මේ දක්වා එකතු කරගත් **සියලුම දෘඪාංග (Hardware), ජාල (Network), පින් සැකසුම් (GPIO Pins), AI සහ පිරිමි රොබෝ කටහඬ, ආහාර මෙනුවේ කෑම වර්ග 56, මේස 8 හි සිතියම් දත්ත, WhatsApp සැකසුම්, සහ මෘදුකාංග API දත්ත** සියල්ලම මෙම තනි ගොනුවට පිළිවෙළකට පෙළගස්වා ඇත.

---

## 1. මූලික ව්‍යාපෘති සහ හෝටල් තොරතුරු (Core Project & Hotel Profile)

| විස්තරය | අගය / දත්තය |
| :--- | :--- |
| **හෝටලයේ නම** | `SIRIDEVI HOTEL` (සිරිදේවි හෝටලය) |
| **රොබෝගේ නම** | `Robot Siri` (රොබෝ සිරි — 100% ස්වයංක්‍රීය සහ කටහඬින් ක්‍රියා කරන AI වේටර් රොබෝ) |
| **ඇණවුම් යන WhatsApp අංකය** | `0768886814` (ජාත්‍යන්තර ආකෘතිය: `94768886814`) |
| **ඇණවුම් සජීවීව ලැබෙන තැන්** | **Admin පුවරුව (`/admin`)** + **මුළුතැන්ගෙයි පුවරුව (`/kitchen`)** + **WhatsApp (`0768886814`)** |
| **මේස සහ ගමනාන්ත ගණන** | මේස 8 (`Table 1` සිට `Table 8` දක්වා) + මුළුතැන්ගෙය (`Kitchen`) + බාර් එක (`Bar`) — මුළු ස්ථාන **10** |
| **මෙනුවේ මුළු ආහාර/බීම ගණන** | එකම ආහාරය දෙවරක් නොමැතිව පෙළගැස්වූ ආහාර සහ බීම වර්ග **56** (කාණ්ඩ 9ක් යටතේ) |
| **පාරිභෝගික භාෂා (Customer UI & Voice)** | **සිංහල • தமிழ் • English** (කතා කරන භාෂාවෙන්ම ස්වයංක්‍රීයව පිළිතුරු දෙයි) |
| **පරිපාලක / මුළුතැන්ගෙය / QR භාෂාව** | **100% සිංහල** (`/admin`, `/kitchen`, `/qr`, `README.md`) |
| **නිල GitHub ගබඩාව (Repository)** | https://github.com/lakshanwijethilaka1-dev/robot-siri-live |

---

## 2. දෘඪාංග සහ ජාල දත්ත (Hardware, OS & Network Inventory)

### 2.1 Raspberry Pi ප්‍රධාන පරිගණකය (Main Robot Brain)
| පරාමිතිය | එකතු කරගත් දත්තය |
| :--- | :--- |
| **SSH User & Hostname** | `lakshansiri@waiter-robot` |
| **Raspberry Pi LAN IP ලිපිනය** | `10.101.40.210` |
| **මෙහෙයුම් පද්ධතිය (OS / Kernel)** | `Linux waiter-robot 6.18.65+rpt-rpi-v8 #1 SMP PREEMPT Debian 1:6.18.65-1+rpt1 aarch64` (64-bit) |
| **ප්‍රධාන පද්ධති ෆෝල්ඩරය** | `/home/lakshansiri/robot-siri-live` (`.venv` Python Virtual Environment සහිතව) |
| **ස්වයංක්‍රීය සේවාව (Systemd Service)** | `robot-siri-live.service` (බලය ලබාදුන් සැණින් ස්වයංක්‍රීයව ක්‍රියාත්මක වේ) |
| **HTTPS / HTTP Ports** | Primary HTTPS: `5443` (SSL `cert.pem` / `key.pem`) • Secondary HTTP Mirror: `5480` |
| **Gemini API Key ගොනු ස්ථාන** | `~/.gemini_key` හෝ `~/gemini_key.txt` හෝ `GEMINI_API_KEY` පරිසර විචල්‍යය |
| **Pi Audio (`aplay -l` / `arecord -l`)** | Pi හි Capture මයික් එකක් නොතිබූ බැවින් **මයික් + කැමරා + තිරය + ස්පීකරය යන 4ම Android දුරකථනයෙන්** ලබාගනී |
| **පැරණි ගොනු අනුකූලතාව (Legacy Sync)** | `~/menu.json` (Backup: `~/menu.json.siri_bak`), `~/orders.json`, සහ Local Port `5000` Bridge සමඟ සම්පූර්ණයෙන් ගැළපේ |

### 2.2 රොබෝගේ හිස — Android ජංගම දුරකථනය (Robot Phone Head)
| උපාංගය | රොබෝ පද්ධතිය තුළ කාර්යය |
| :--- | :--- |
| **🎤 මයික්‍රෆෝනය (Microphone)** | පාරිභෝගිකයා කියන දේ සිංහල, දෙමළ හෝ ඉංග්‍රීසි භාෂාවෙන් අඛණ්ඩව අසාගෙන සිටීම (`580ms` Fast VAD) |
| **📷 ඉදිරිපස කැමරාව (Front Camera)** | 1) පාරිභෝගිකයා හැරෙන පැත්තට ඇස් හැරවීම (`Live Eye-Tracking`)<br>2) කලාප 3ක (`Left/Center/Right`) බාධක හඳුනාගැනීම<br>3) Admin පුවරුවට සජීවී දර්ශන යැවීම |
| **🖥️ පූර්ණ තිරය (Fullscreen Display)** | සජීවී රොබෝ මුහුණ (හැඟීම් 8ක්) සහ *"මෙනු එක"* කියූ සැණින් මුළු තිරය පුරාම වැටෙන ආහාර 56ක මෙනුපත |
| **🔊 ස්පීකරය (Speaker)** | WebAudio Male Robot DSP හරහා ගැඹුරු පිරිමි රොබෝ කටහඬින් පිළිතුරු දීම |
| **🔋 දුරකථන බැටරි මිනුම** | බැටරි ප්‍රතිශතය සජීවීව `/api/battery` වෙත යවන අතර `< 20%` වූ විට රොබෝ ස්වයංක්‍රීයව මුළුතැන්ගෙයට පැමිණේ |

### 2.3 ESP32 මෝටර් සහ Ultrasonic සංවේදක පින් සැකැස්ම (`robot_siri_esp32.ino`)
| කොටස / සංවේදකය | Pin නාමය | ESP32 GPIO අංකය | විස්තරය |
| :--- | :--- | :--- | :--- |
| **L298N Motor Driver** | `ENA` (වම් PWM) | `GPIO 14` | වම් රෝදයේ වේග පාලනය (`PWM 80–255`, Default: `180`) |
| **L298N Motor Driver** | `IN1` (වම් ඉදිරියට) | `GPIO 27` | වම් මෝටරය ඉදිරියට |
| **L298N Motor Driver** | `IN2` (වම් පසුපසට) | `GPIO 26` | වම් මෝටරය පසුපසට |
| **L298N Motor Driver** | `IN3` (දකුණු ඉදිරියට) | `GPIO 25` | දකුණු මෝටරය ඉදිරියට |
| **L298N Motor Driver** | `IN4` (දකුණු පසුපසට) | `GPIO 33` | දකුණු මෝටරය පසුපසට |
| **L298N Motor Driver** | `ENB` (දකුණු PWM) | `GPIO 32` | දකුණු රෝදයේ වේග පාලනය (`PWM 80–255`, Default: `180`) |
| **HC-SR04 (වම් — Left)** | `TRIG_L` / `ECHO_L` | `GPIO 18` / `GPIO 19` | වම් පස බාධක දුර මැනීම (`4cm – 220cm`) |
| **HC-SR04 (මැද — Center)** | `TRIG_C` / `ECHO_C` | `GPIO 5` / `GPIO 17` | ඉදිරිපස බාධක `< 28cm` නම් `<10ms` දී ස්වයංක්‍රීය හදිසි නැවතුම |
| **HC-SR04 (දකුණ — Right)** | `TRIG_R` / `ECHO_R` | `GPIO 16` / `GPIO 4` | දකුණු පස බාධක දුර මැනීම (`4cm – 220cm`) |
| **Tray Plate Sensor (අමතර)** | `PIN_TRAY` | `GPIO 23` | පාරිභෝගිකයා තැටියෙන් පිඟාන ගත් විට ඉබේම ආපසු කුස්සියට එවීමට |
| **12V Battery ADC (අමතර)** | `PIN_BAT_ADC` | `GPIO 34` | `R1=30kΩ, R2=7.5kΩ` Voltage Divider හරහා 12V බැටරිය මැනීමට |
| **ESP32 ජාල සැකසුම** | `UDP 4210` + `HTTP 80` | `WiFi.setSleep(false)` | Wi-Fi නිද්‍රා මාදිලිය අක්‍රිය කර `<1ms` UDP වේගයෙන් මෝටර් විධාන ලබාගනී |

---

## 3. AI මොළය, වේගවත් සම්බන්ධතාව සහ 100% පිරිමි රොබෝ කටහඬ දත්ත

| අංගය | සකසා ඇති අගය සහ ක්‍රියාකාරිත්වය |
| :--- | :--- |
| **ප්‍රධාන AI මොඩලය** | Google Gemini `gemini-2.5-flash` (Persistent Reusable Client) |
| **Gemini AI හිත (`Thinking Budget`)** | **`30`** (`ThinkingConfig(thinking_budget=30)` — Admin Settings වලින්ද වෙනස් කළ හැක) |
| **ක්ෂණික දේශීය හඬ විධාන (`Fast-Path`)** | *"මෙනු එක"*, *"නවතින්න"*, *"ඉදිරියට"*, *"පසුපසට"*, *"මේස 1..8"*, *"කුස්සියට"* වැනි විධාන **`< 1ms`** වේගයෙන් ක්‍රියාත්මක වේ |
| **නොකැඩෙන සජීවී සම්බන්ධතාවය** | Persistent Server-Sent Events (`/api/stream?role=customer` / `admin` / `kitchen`) — `<10ms` Real-Time Push |
| **ගැහැණු කටහඬ අවහිරය (`Anti-Female Lock`)** | Server එකේ සහ Android Browser එකේ සියලුම ගැහැණු හඬවල් (`Thilini`, `Saranya`, `Jenny`, Android Female TTS) 100% තහනම් කර ඇත |
| **පිරිමි හඬ — 1 වන ස්ථරය (Neural Male)** | සිංහල: `si-LK-SameeraNeural` • දෙමළ: `ta-LK-KumarNeural` • English: `en-US-ChristopherNeural` (`Pitch: -10Hz`, `Rate: +6%`) |
| **පිරිමි හඬ — 2 වන ස්ථරය (Gemini Male)** | `gemini-2.5-flash-preview-tts` — ගැඹුරු පිරිමි කටහඬ: `Charon` |
| **පිරිමි හඬ — 3 වන ස්ථරය (Offline Male)** | අන්තර්ජාලය නැති විට: `espeak-ng -v si+m3` / `ta+m3` / `en+m3 -p 26 -s 150` |
| **WebAudio පිරිමි රොබෝ හඬ DSP** | `175Hz (+5.5dB)` පිරිමි Bass Boost + `2650Hz (+3dB)` පැහැදිලි බව + `13ms` Metallic Robot Resonator |
| **රොබෝගේ සජීවී මුහුණේ හැඟීම් 8** | `happy`, `curious`, `excited`, `wink`, `thinking`, `dancing`, `sleepy`, `alert` |

---

## 4. සිරිදේවි හෝටලයේ සම්පූර්ණ ආහාර සහ බීම මෙනු දත්ත (වර්ග 56)

### 4.1 කාණ්ඩ අනුව සාරාංශය
| කාණ්ඩය (Category) | ආහාර / බීම ගණන |
| :--- | :---: |
| **කෙටි කෑම (Short Eats)** | 10 |
| **බන් සහ සබ්මැරීන් (Buns & Subs)** | 3 |
| **බත් සහ කරි (Rice & Curry)** | 7 |
| **කොත්තු (Kottu)** | 7 |
| **ෆ්‍රයිඩ් රයිස් (Fried Rice)** | 6 |
| **නූඩ්ල්ස් (Noodles)** | 3 |
| **රොටි, ආප්ප සහ තෝසේ (Roti & Hoppers)** | 8 |
| **කරි වර්ග (Curries)** | 8 |
| **බීම වර්ග (Drinks)** | 4 |
| **මුළු එකතුව (Total Unique Items)** | **56** |

### 4.2 ආහාර සහ බීම වර්ග 56 හි සම්පූර්ණ දත්ත වගුව (`default_menu.json`)
| # | ID | කාණ්ඩය | සිංහල නම | දෙමළ නම (தமிழ்) | English Name | මිල (රු.) | ඡායාරූප ගොනුව |
| :---: | :--- | :--- | :--- | :--- | :--- | ---: | :--- |
| 1 | `biththara_samosa` | Short Eats | **බිත්තර සමෝසා** | முட்டை சமோசா | Biththara Samosa | 80 | `/static/foods/biththara_samosa.jpg` |
| 2 | `crispy_samosa` | Short Eats | **ක්‍රිස්පි සමෝසා** | மொறுமொறு சமோசா | Crispy Samosa | 80 | `/static/foods/crispy_samosa.jpg` |
| 3 | `uludu_wade` | Short Eats | **උළුඳු වඩේ** | உளுந்து வடை | Uludu Wade | 80 | `/static/foods/uludu_wade.jpg` |
| 4 | `parippu_wade` | Short Eats | **පරිප්පු වඩේ** | பருப்பு வடை | Parippu Wade | 20 | `/static/foods/parippu_wade.jpg` |
| 5 | `chicken_roll` | Short Eats | **චිකන් රෝල්** | சிக்கன் ரோல் | Chicken Roll | 120 | `/static/foods/chicken_roll.jpg` |
| 6 | `maalu_rolls` | Short Eats | **මාළු රෝල්ස්** | மீன் ரோல் | Fish Roll | 100 | `/static/foods/chicken_roll.jpg` |
| 7 | `chicken_roti_roll` | Short Eats | **චිකන් රොටි රෝල්** | சிக்கன் ரொட்டி ரோல் | Chicken Roti Roll | 150 | `/static/foods/chicken_roti_roll.jpg` |
| 8 | `biththara_patties` | Short Eats | **බිත්තර පැටිස්** | முட்டை பற்றீஸ் | Egg Patties | 80 | `/static/foods/crispy_samosa.jpg` |
| 9 | `elawalu_roti` | Short Eats | **එළවළු රොටි** | மரக்கறி ரொட்டி | Vegetable Roti | 80 | `/static/foods/crispy_samosa.jpg` |
| 10 | `maalu_roti` | Short Eats | **මාළු රොටි** | மீன் ரொட்டி | Fish Roti | 100 | `/static/foods/crispy_samosa.jpg` |
| 11 | `grill_chicken_sub` | Buns & Subs | **චිකන් සබ්මැරීන්** | கிரில் சிக்கன் சப் | Grill Chicken Sub | 650 | `/static/foods/grill_chicken_sub.jpg` |
| 12 | `omelette_burger_bun` | Buns & Subs | **ඔම්ලට් බර්ගර් බන්** | ஆம்லெட் பர்கர் பன் | Omelette Burger Bun | 250 | `/static/foods/grill_chicken_sub.jpg` |
| 13 | `hot_dog` | Buns & Subs | **හොට් ඩෝග්** | ஹாட் டாக் | Hot Dog | 300 | `/static/foods/grill_chicken_sub.jpg` |
| 14 | `elawalu_bath` | Rice & Curry | **එළවළු බත් එක** | மரக்கறி சோறு | Elawalu Bath Eka | 350 | `/static/foods/elawalu_bath.jpg` |
| 15 | `biththara_bath` | Rice & Curry | **බිත්තර බත් එක** | முட்டை சோறு | Biththara Bath Eka | 400 | `/static/foods/biththara_bath.jpg` |
| 16 | `biththara_curry_bath` | Rice & Curry | **බිත්තර කරි බත්** | முட்டை கறி சோறு | Biththara Curry Bath | 420 | `/static/foods/biththara_curry_bath.jpg` |
| 17 | `haalmesso_bath` | Rice & Curry | **හාල්මැස්සෝ බත් එක** | நெத்தலி சோறு | Haalmesso Bath Eka | 400 | `/static/foods/haalmesso_bath.jpg` |
| 18 | `maalu_bath` | Rice & Curry | **මාළු බත් එක** | மீன் சோறு | Maalu Bath Eka | 450 | `/static/foods/maalu_bath.jpg` |
| 19 | `chicken_bath` | Rice & Curry | **චිකන් බත් එක** | சிக்கன் சோறு | Chicken Bath Eka | 500 | `/static/foods/chicken_bath.jpg` |
| 20 | `special_chicken_bath` | Rice & Curry | **ස්පෙෂල් චිකන් බත්** | ஸ்பெஷல் சிக்கன் சோறு | Special Chicken Bath | 650 | `/static/foods/special_chicken_bath.jpg` |
| 21 | `biththara_kottu` | Kottu | **බිත්තර කොත්තු** | முட்டை கொத்து | Egg Kottu | 700 | `/static/foods/biththara_idi_appa_kottu.jpg` |
| 22 | `chicken_kottu` | Kottu | **චිකන් කොත්තු** | சிக்கன் கொத்து | Chicken Kottu | 900 | `/static/foods/chicken_kottu.jpg` |
| 23 | `biththara_idi_appa_kottu` | Kottu | **බිත්තර ඉඳි ආප්ප කොත්තු** | முட்டை இடியாப்ப கொத்து | Biththara Idi Appa Kottu | 700 | `/static/foods/biththara_idi_appa_kottu.jpg` |
| 24 | `chicken_idi_appa_kottu` | Kottu | **චිකන් ඉඳි ආප්ප කොත්තු** | சிக்கன் இடியாப்ப கொத்து | Chicken Idi Appa Kottu | 850 | `/static/foods/chicken_idi_appa_kottu.jpg` |
| 25 | `seafood_kottu` | Kottu | **සීෆුඩ් කොත්තු** | கடலுணவு கொத்து | Seafood Kottu | 950 | `/static/foods/seafood_kottu.jpg` |
| 26 | `mix_kottu` | Kottu | **මික්ස් කොත්තු** | மிக்ஸ் கொத்து | Mix Kottu | 1000 | `/static/foods/mix_kottu.jpg` |
| 27 | `special_kottu` | Kottu | **ස්පෙෂල් කොත්තු** | ஸ்பெஷல் கொத்து | Special Kottu | 1100 | `/static/foods/mix_kottu.jpg` |
| 28 | `biththara_fried_rice` | Fried Rice | **බිත්තර ෆ්‍රයිඩ් රයිස්** | முட்டை பிரைட் ரைஸ் | Egg Fried Rice | 700 | `/static/foods/omelette_fried_rice.jpg` |
| 29 | `omelette_fried_rice` | Fried Rice | **ඔම්ලට් ෆ්‍රයිඩ් රයිස්** | ஆம்லெட் பிரைட் ரைஸ் | Omelette Fried Rice | 750 | `/static/foods/omelette_fried_rice.jpg` |
| 30 | `chicken_fried_rice` | Fried Rice | **චිකන් ෆ්‍රයිඩ් රයිස්** | சிக்கன் பிரைட் ரைஸ் | Chicken Fried Rice | 900 | `/static/foods/chicken_fried_rice.jpg` |
| 31 | `seafood_fried_rice` | Fried Rice | **සීෆුඩ් ෆ්‍රයිඩ් රයිස්** | கடலுணவு பிரைட் ரைஸ் | Seafood Fried Rice | 950 | `/static/foods/seafood_fried_rice.jpg` |
| 32 | `mix_fried_rice` | Fried Rice | **මික්ස් ෆ්‍රයිඩ් රයිස්** | மிக்ஸ் பிரைட் ரைஸ் | Mix Fried Rice | 1000 | `/static/foods/mix_fried_rice.jpg` |
| 33 | `special_fried_rice` | Fried Rice | **ස්පෙෂල් ෆ්‍රයිඩ් රයිස්** | ஸ்பெஷல் பிரைட் ரைஸ் | Special Fried Rice | 1100 | `/static/foods/mix_fried_rice.jpg` |
| 34 | `egg_noodles` | Noodles | **එග් නූඩ්ල්ස්** | முட்டை நூடுல்ஸ் | Egg Noodles | 450 | `/static/foods/chicken_noodles.jpg` |
| 35 | `chicken_noodles` | Noodles | **චිකන් නූඩ්ල්ස්** | சிக்கன் நூடுல்ஸ் | Chicken Noodles | 520 | `/static/foods/chicken_noodles.jpg` |
| 36 | `seafood_noodles` | Noodles | **සීෆුඩ් නූඩ්ල්ස්** | கடலுணவு நூடுல்ஸ் | Seafood Noodles | 850 | `/static/foods/seafood_noodles.jpg` |
| 37 | `idi_appa` | Roti & Hoppers | **ඉඳි ආප්ප** | இடியாப்பம் | Idi Appa (String Hoppers) | 200 | `/static/foods/idi_appa.jpg` |
| 38 | `appa` | Roti & Hoppers | **ආප්ප (2ක්)** | அப்பம் (2) | Hoppers (2 pcs) | 180 | `/static/foods/appa.svg` |
| 39 | `pol_roti` | Roti & Hoppers | **පොල් රොටි** | தேங்காய் ரொட்டி | Pol Roti | 100 | `/static/foods/pol_roti.jpg` |
| 40 | `parata` | Roti & Hoppers | **පරාටා** | பரோட்டா | Parata | 50 | `/static/foods/parata.jpg` |
| 41 | `biththara_roti` | Roti & Hoppers | **බිත්තර රොටි** | முட்டை ரொட்டி | Egg Roti | 110 | `/static/foods/parata.jpg` |
| 42 | `masala_thosai` | Roti & Hoppers | **මසාලා තෝසේ** | மசாலா தோசை | Masala Thosai | 250 | `/static/foods/masala_thosai.jpg` |
| 43 | `plain_thosai` | Roti & Hoppers | **තෝසේ** | தோசை | Plain Thosai | 60 | `/static/foods/masala_thosai.jpg` |
| 44 | `roast_paan` | Roti & Hoppers | **රෝස් පාන්** | ரோஸ்ட் பாண் | Roast Paan | 80 | `/static/foods/roast_paan.jpg` |
| 45 | `parippu_curry` | Curries | **පරිප්පු කරි** | பருப்பு கறி | Parippu Curry | 130 | `/static/foods/parippu_curry.jpg` |
| 46 | `ala_kiri_hodi` | Curries | **අල කිරි හොදි** | உருளைக்கிழங்கு சொதி | Ala Kiri Hodi | 130 | `/static/foods/ala_kiri_hodi.jpg` |
| 47 | `maalu_curry` | Curries | **මාළු කරි** | மீன் கறி | Fish Curry | 250 | `/static/foods/fish_curry.jpg` |
| 48 | `chicken_curry` | Curries | **චිකන් කරි** | சிக்கன் கறி | Chicken Curry | 300 | `/static/foods/chicken_curry.jpg` |
| 49 | `maalu_ambul_thiyal` | Curries | **මාළු ඇඹුල් තියල්** | மீன் அம்புல்தியல் | Fish Ambul Thiyal | 450 | `/static/foods/fish_curry.jpg` |
| 50 | `raabu_kirata` | Curries | **රාබු කිරට** | முள்ளங்கி பால் கறி | Radish White Curry | 350 | `/static/foods/ala_kiri_hodi.jpg` |
| 51 | `raabu_thel_daala` | Curries | **රාබු තෙල් දාලා** | முள்ளங்கி பிரட்டல் | Tempered Radish | 380 | `/static/foods/parippu_curry.jpg` |
| 52 | `dambala_thel_daala` | Curries | **දඹල තෙල් දාලා** | சிறகவரை பிரட்டல் | Tempered Winged Beans | 380 | `/static/foods/parippu_curry.jpg` |
| 53 | `tea` | Drinks | **තේ** | தேநீர் | Plain Tea | 100 | `/static/foods/tea.svg` |
| 54 | `kiri_tea` | Drinks | **කිරි තේ** | பால் தேநீர் | Milk Tea | 150 | `/static/foods/kiri_tea.svg` |
| 55 | `soda` | Drinks | **සෝඩා** | சோடா | Soda | 200 | `/static/foods/soda.svg` |
| 56 | `coca_cola` | Drinks | **කොකා කෝලා** | கொக்காகோலா | Coca-Cola | 250 | `/static/foods/coca_cola.svg` |

---

## 5. මේස 8, මුළුතැන්ගෙය සහ බාර් එකේ ස්වයංක්‍රීය ගමන් දත්ත (`siri_nav_core.py` & `stations.json`)

### 5.1 24×16 හෝටල් සිතියමේ ඛණ්ඩාංක සහ පෙරනිමි ගමන් පියවර
| ස්ථානය (Station) | සිංහල නාමය | 24×16 A* සිතියම් ඛණ්ඩාංක `(X, Y)` | පෙරනිමි ගමන් පියවර (`DEFAULT_STATIONS`) |
| :--- | :--- | :---: | :--- |
| `Kitchen` | මුළුතැන්ගෙය ( ආරම්භක ස්ථානය ) | `(2, 8)` | `backward 3.0s` → `stop 0.2s` |
| `Bar` | බාර් එක / කවුන්ටරය | `(2, 2)` | `left 1.0s` → `forward 2.0s` → `stop 0.2s` |
| `Table 1` | මේස අංක 1 | `(7, 3)` | `forward 2.5s` → `stop 0.2s` |
| `Table 2` | මේස අංක 2 | `(12, 3)` | `forward 3.5s` → `left 0.8s` → `stop 0.2s` |
| `Table 3` | මේස අංක 3 | `(17, 3)` | `forward 3.5s` → `right 0.8s` → `stop 0.2s` |
| `Table 4` | මේස අංක 4 | `(21, 3)` | `forward 5.0s` → `stop 0.2s` |
| `Table 5` | මේස අංක 5 | `(7, 13)` | `forward 5.5s` → `left 0.8s` → `stop 0.2s` |
| `Table 6` | මේස අංක 6 | `(12, 13)` | `forward 5.5s` → `right 0.8s` → `stop 0.2s` |
| `Table 7` | මේස අංක 7 | `(17, 13)` | `forward 7.0s` → `left 0.8s` → `stop 0.2s` |
| `Table 8` | මේස අංක 8 | `(21, 13)` | `forward 7.0s` → `right 0.8s` → `stop 0.2s` |

### 5.2 ස්වයංක්‍රීය පාලන සහ ඉගැන්වීමේ ප්‍රකාරයේ (`Teaching Mode`) දත්ත
- **පාර ඉගැන්වීමේ ක්‍රම 3 (`/admin` → ඉගැන්වීමේ ප්‍රකාරය):**
  1. **ඔබාගෙන එළවා පාර ඉගැන්වීම (`Hold-to-Drive Live Stopwatch`):** බොත්තම් ඔබාගෙන සිටින කාලය තත්පර දශමයටම මැන ගමන් මාර්ගය සුරකින අතර, ආපසු මුළුතැන්ගෙයට එන මාර්ගය (`Return:Table 1..8`) ස්වයංක්‍රීයව නිර්මාණය කරයි.
  2. **2D සජීවී රේඩාර් සිතියම මත ලකුණු කිරීම (`24×16 A* Map Click-to-Pin`):** බාධක මඟහැර යන කෙටිම A* මාර්ගය ස්වයංක්‍රීයව සොයාගනී.
  3. **කටහඬින් පාර ඉගැන්වීම (`Voice Path Teaching`):** කටහඬින්ම පියවර ලබා දී මාර්ගය සුරැකිය හැක.
- **Autopilot ක්‍රියාවලිය:** මුළුතැන්ගෙයින් **`✅ සූදානම් (යවන්න)`** එබූ විට මේසයට ගොස්, ආහාර ලබාගන්නා තුරු තත්පර `20`ක් (`pickup_wait_sec: 20`) හෝ පාරිභෝගිකයා *"ස්තූතියි"* කියන තුරු රැඳී සිට ස්වයංක්‍රීයව ආපසු මුළුතැන්ගෙයට පැමිණේ.
- **ROS2 අනුකූලතාව (`Ros2OptionalBridge`):** Raspberry Pi හි `rclpy` ස්ථාපනය කර ඇත්නම් `/cmd_vel` (`geometry_msgs/Twist`) වෙත ස්වයංක්‍රීයව විධාන නිකුත් කරයි.

---

## 6. වෙබ් අතුරුමුහුණත්, API Endpoints සහ ගොනු ව්‍යුහය

### 6.1 ප්‍රධාන වෙබ් ලිපින (Web Interfaces — Pi IP `10.101.40.210` සඳහා)
| අතුරුමුහුණත | භාෂාව | URL ලිපිනය |
| :--- | :--- | :--- |
| **📱 රොබෝගේ ප්‍රධාන මුහුණත (Phone Head)** | සිංහල • தமிழ் • English | `https://10.101.40.210:5443/` (හෝ `/customer`) |
| **⚙️ ප්‍රධාන පරිපාලක සහ Teaching පුවරුව (Admin)** | 100% සිංහල | `https://10.101.40.210:5443/admin` |
| **🍳 මුළුතැන්ගෙයි ඇණවුම් පුවරුව (Kitchen KDS)** | 100% සිංහල | `https://10.101.40.210:5443/kitchen` |
| **🖨️ මේස 1–8 QR කේත මුද්‍රණ පිටුව** | 100% සිංහල | `https://10.101.40.210:5443/qr` |
| **🪑 මේස 1–8 පාරිභෝගික QR ඇණවුම් පිටු** | සිංහල • தமிழ் • English | `https://10.101.40.210:5443/table/1` සිට `/table/8` දක්වා |

### 6.2 පද්ධතියේ දත්ත ගොනු (JSON & System Files)
| ගොනුව | අන්තර්ගත දත්තය |
| :--- | :--- |
| `default_menu.json` / `menu_data.json` / `~/menu.json` | ආහාර සහ බීම වර්ග 56 හි නම් (භාෂා 3න්), මිල ගණන්, කාණ්ඩ සහ ඡායාරූප |
| `~/orders.json` | සියලුම පාරිභෝගික ඇණවුම්, මේස අංක, තත්ත්වය (`pending/cooking/ready/delivered`), එකතුව සහ WhatsApp URL |
| `stations.json` | මේස 1–8, මුළුතැන්ගෙය, බාර් එක සහ උගන්වන ලද ගමන් මාර්ග (`Return:...` ඇතුළුව) |
| `settings.json` | මෝටර් වේගය (`180`), `gemini_thinking_budget` (`30`), පිරිමි හඬ සැකසුම් (`-10Hz`), WhatsApp (`94768886814`), ESP32 IP |
| `siri_live_server.py` | ප්‍රධාන Flask + SSE + Gemini AI + WhatsApp + `<1ms` UDP මෝටර් පාලක Server එක |
| `siri_voice_engine.py` | ස්ථර 3ක 100% පිරිමි රොබෝ කටහඬ එන්ජිම (Anti-Female Voice Lock සහිතව) |
| `siri_nav_core.py` | `24×16` 2D A* ස්වයංක්‍රීය මාර්ග සෙවීම සහ බාධක මඟහැරීමේ එන්ජිම |
| `esp32_firmware/robot_siri_esp32/robot_siri_esp32.ino` | ESP32 මෝටර්, Ultrasonic බාධක සහ UDP Port `4210` Firmware කේතය |
| `install_autostart.sh` / `update_siri.sh` / `requirements.txt` | ස්වයංක්‍රීය `.venv`, පැකේජ සහ `systemd` සේවා ස්ථාපන ගොනු |

### 6.3 සියලුම API Endpoints ලැයිස්තුව
| Endpoint | Method | කාර්යය |
| :--- | :---: | :--- |
| `/api/stream` | `GET` | නොකැඩෙන සජීවී SSE දත්ත හුවමාරුව (`customer`, `admin`, `kitchen`) |
| `/api/bootstrap` & `/api/state` | `GET/POST` | සම්පූර්ණ රොබෝ තත්ත්වය, මෙනුව, ඇණවුම් සහ සැකසුම් ලබාගැනීම |
| `/api/live/interact` | `POST` | කටහඬ + කැමරා රූපය යවා Gemini AI (`thinking_budget=30`) සහ පිරිමි රොබෝ හඬ ලබාගැනීම |
| `/api/voice/status` & `/api/voice/test` | `GET/POST` | පිරිමි රොබෝ කටහඬ එන්ජිමේ තත්ත්වය සහ සජීවී හඬ පරීක්ෂාව |
| `/api/announce` | `POST` | Admin වෙතින් රොබෝ ලවා ඕනෑම පණිවිඩයක් පිරිමි රොබෝ හඬින් ප්‍රකාශ කරවීම |
| `/api/orders` & `/api/orders/<id>/status` | `GET/POST` | ඇණවුම් නිර්මාණය (Admin + Kitchen + WhatsApp `0768886814`) සහ බෙදාහැරීමට යැවීම |
| `/api/menu` & `/api/menu/upload` | `GET/POST` | මෙනුවේ ආහාර එකතු කිරීම, මිල වෙනස් කිරීම, Sold-Out කිරීම සහ ඡායාරූප උඩුගත කිරීම |
| `/api/motor/<cmd>` & `/api/motor/maneuver` | `GET/POST` | හදිසි D-Pad ගමන් විධාන (`forward`, `backward`, `left`, `right`, `stop`, `spin360`, `dance`) |
| `/api/teach/live` | `GET/POST` | Teaching Mode පියවර පටිගත කිරීම, පරීක්ෂා කිරීම සහ `Auto-Return` සහිතව සුරැකීම |
| `/api/stations` & `/api/stations/go` | `GET/POST` | මේස 1–8, මුළුතැන්ගෙය හෝ බාර් එක වෙත ස්වයංක්‍රීයව රොබෝ යැවීම |
| `/api/nav/map`, `/api/nav/sensor`, `/api/nav/obstacle` | `GET/POST` | 2D A* සිතියම, ESP32 Ultrasonic දත්ත සහ බාධක යාවත්කාලීන කිරීම |
| `/api/autopilot/config` & `/api/autopilot/pickup_done` | `GET/POST` | Autopilot සැකසුම් සහ ආහාර ලබාගත් පසු ආපසු මුළුතැන්ගෙයට කැඳවීම |
| `/api/camera/frame` & `/api/camera/latest.jpg` | `GET/POST` | දුරකථන කැමරාවෙන් Admin පුවරුවට සජීවී වීඩියෝ රූප රාමු ලබාදීම |
| `/api/battery` & `/api/sales/summary` | `GET/POST` | බැටරි මට්ටම (`<20%` ආරක්ෂාව) සහ දෛනික ආදායම් වාර්තාව |
| `/api/webhook/order` & `/api/webhook/call_robot` | `POST` | බාහිර පද්ධති හරහා ඇණවුම් එවීම හෝ මේසයකට රොබෝ කැඳවීම |
| `/api/settings` & `/api/admin/remote_ui` | `GET/POST` | පද්ධති සැකසුම් සහ දුරස්ථ තිර පාලනය |

---

## 7. Raspberry Pi ක්‍රියාත්මක කිරීමේ ප්‍රධාන විධාන (Quick Commands)

```bash
# 1. අලුතින්ම ස්ථාපනය කිරීමට:
cd ~ && git clone https://github.com/lakshanwijethilaka1-dev/robot-siri-live.git && cd robot-siri-live && bash install_autostart.sh

# 2. දැනට පවතින පද්ධතිය යාවත්කාලීන කිරීමට:
cd ~/robot-siri-live && git pull && bash install_autostart.sh

# 3. සේවාවේ සජීවී තත්ත්වය සහ ලොග් පරීක්ෂා කිරීමට:
sudo systemctl status robot-siri-live -n 20
```
