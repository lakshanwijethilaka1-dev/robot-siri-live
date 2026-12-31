# 🤖 රොබෝ සිරි (Robot Siri Live) — 100% ස්වයංක්‍රීය සහ පිරිමි රොබෝ කටහඬින් ක්‍රියා කරන AI වේටර් රොබෝ පද්ධතිය (සිරිදේවි හෝටලය)

**Raspberry Pi (`lakshansiri@waiter-robot`) + ESP32 + Android ජංගම දුරකථනයක් (රොබෝගේ හිස ලෙස: මයික් + කැමරා + තිරය + ස්පීකරය)** භාවිතා කර ක්‍රියාත්මක වන, **සිංහල • தமிழ் • English** භාෂා 3න්ම කස්ටමර්ලා සමඟ කතා කරන සහ **100% සිංහල ඇඩ්මින්/කුස්සිය පාලක පුවරුවක්** සහිත පූර්ණ ස්වයංක්‍රීය AI වේටර් රොබෝ පද්ධතියයි.

---

## ✨ සම්පූර්ණ පද්ධතියේ විශේෂාංග

1. **🎙️ 100% සහතික කළ පිරිමි රොබෝ කටහඬ (`siri_voice_engine.py` — ස්ථර 3ක ආරක්ෂාව):**
   - ගැහැණු කටහඬවල් සම්පූර්ණයෙන්ම අවහිර කර ඇත!
   - **1 වන ස්ථරය (Neural පිරිමි හඬ `-10Hz` + Robot Metallic DSP):** සිංහල (`si-LK-SameeraNeural`), දෙමළ (`ta-LK-KumarNeural`), ඉංග්‍රීසි (`en-US-ChristopherNeural`).
   - **2 වන ස්ථරය (Gemini Native පිරිමි හඬ):** Google Gemini `Charon` ගැඹුරු පිරිමි හඬ.
   - **3 වන ස්ථරය (Offline පිරිමි රොබෝ හඬ):** අන්තර්ජාලය නොමැති විටද `espeak-ng (+m3 -p 26)` හරහා පිරිමි රොබෝ කටහඬින් කතා කරයි.
2. **⚡ අධිවේගී ස්ථාවර සම්බන්ධතාවය + `Gemini හිත = 30`:**
   - `/api/stream` (Persistent SSE) හරහා දුරකථනය, ඇඩ්මින් සහ කුස්සිය පැය 24 පුරාම නොකැඩෙන තනි සජීවී සම්බන්ධතාවයකින් බැඳී පවතී (`<10ms` වේගය).
   - `ThinkingConfig(thinking_budget=30)` සහ ස්ථාවර Gemini සම්බන්ධතාවය මඟින් බුද්ධිමත් හා ක්ෂණික පිළිතුරු ලබා දෙයි.
   - ESP32 වෙත `WiFi No-Sleep` + `UDP Port 4210` + `HTTP Keep-Alive` හරහා මිලිතත්පර 1ට අඩු (`<1ms`) වේගයෙන් මෝටර් විධාන යවයි.
3. **👀 සජීවී ඇස් හැරවීම (Live Eye-Tracking) සහ මුහුණේ ඉරියව් 8ක්:**
   - ඉදිරිපස කැමරාවෙන් කස්ටමර් හැරෙන පැත්තට ඇස් සහ හිස හරවයි; කස්ටමර් ලඟට පැමිණි විට ඉබේම ආචාර කරයි.
4. **🍽️ මුළු තිරය පුරාම වැටෙන මෙනුපත (Full-Screen Voice Menu — කෑම වර්ග 56):**
   - *"මෙනු එක"* / *"Menu"* / *"மெனு"* කියූ සැනින් එකම කෑම දෙපාරක් නොවැටෙන සේ සැබෑ පින්තූර සහිත කෑම 56ම Full Screen පෙන්වයි (`සිංහල • தமிழ் • English`).
5. **🎓 රොබෝට පාර උගන්වන මාදිලිය (Teaching Mode — ක්‍රම 3කි):**
   - **ඔබාගෙන එළවා පාර ඉගැන්වීම (Hold-to-Drive Stopwatch)** + **ආපසු කුස්සියට එන පාර ඉබේම සෑදීම (`Auto-Return`)**.
   - **2D රේඩාර් සිතියම මත මේස ලකුණු කිරීම** සහ **කටහඬින් පාර ඉගැන්වීම**.
6. **🛰️ 100% ස්වයංක්‍රීය බෙදාහැරීම සහ බාධක මඟහැරීම (`siri_nav_core.py` — 2D A\* + ROS2 Ready):**
   - කුස්සියෙන් හෝ ඇඩ්මින් පුවරුවෙන් **`✅ සූදානම් (යවන්න)`** එබූ සැනින් රොබෝ බාධක මඟහැර මේසයට ගොස්, කෑම ලබාගත් පසු (*"ස්තූතියි"* කියූ විට හෝ තත්පර 20කින්) ඉබේම ආපසු කුස්සියට පැමිණේ.
7. **📲 මේස 1–8 QR කේත (`/qr`, `/table/1..8`) + ඇඩ්මින් හදිසි ධාවන බොත්තම් + WhatsApp (`0768886814`) + ආදායම් වාර්තාව + බැටරි ආරක්ෂාව (`<20%`).**

---

## 🚀 Raspberry Pi (`lakshansiri@waiter-robot`) වෙත සියල්ල එකවර දාගැනීම (එකම Command එකයි!)

ඔබේ Raspberry Pi (`lakshansiri@waiter-robot:~ $`) Terminal එකේ පහත **තනි පේළිය** Copy කර Paste කර Enter කරන්න (අලුතින්ම දැමීමට සහ යාවත්කාලීන කිරීමට දෙකටම මෙම එකම Command එක වැඩ කරයි):

```bash
curl -fsSL https://raw.githubusercontent.com/lakshanwijethilaka1-dev/robot-siri-live/main/install_all.sh | bash
```

*(විකල්ප ලෙස Git මඟින් කෙලින්ම ක්‍රියාත්මක කිරීමට:)*
```bash
cd ~ && ([ -d robot-siri-live/.git ] && git -C robot-siri-live pull || git clone https://github.com/lakshanwijethilaka1-dev/robot-siri-live.git) && bash ~/robot-siri-live/install_autostart.sh
```

---

## 🌐 පද්ධතියේ Links (උදා: Pi IP එක `10.101.40.210` නම්)

| අතුරුමුහුණත | භාෂාව | Link එක (URL) |
|---|---|---|
| 📱 **රොබෝගේ ප්‍රධාන මුහුණත (Phone Head)** | සිංහල • தமிழ் • English | `https://10.101.40.210:5443/` |
| 🍳 **කුස්සියේ ඇණවුම් පුවරුව (Kitchen)** | 100% සිංහල | `https://10.101.40.210:5443/kitchen` |
| ⚙️ **ප්‍රධාන පාලක පුවරුව සහ පාර උගන්වන මාදිලිය (Admin)** | 100% සිංහල | `https://10.101.40.210:5443/admin` |
| 🖨️ **මේස 1–8 QR ස්ටිකර් පත්‍රිකාව (Print)** | 100% සිංහල | `https://10.101.40.210:5443/qr` |
| 🪑 **මේස 1–8 කස්ටමර් ජංගම QR මෙනුපත** | සිංහල • தமிழ் • English | `https://10.101.40.210:5443/table/1` .. `/table/8` |

---

## 📂 පිළිවෙලට සකසා ඇති ගොනු ව්‍යුහය (Project Structure)

- `siri_live_server.py` — ප්‍රධාන AI, SSE ස්ථාවර සම්බන්ධතා, ඇණවුම්, WhatsApp (`0768886814`) සහ UDP මෝටර් සර්වරය
- `siri_voice_engine.py` — ස්ථර 3කින් යුත් 100% සහතික කළ පිරිමි රොබෝ කටහඬ එන්ජිම
- `siri_nav_core.py` — 2D A\* ස්වයංක්‍රීය මාර්ග සෙවීම, බාධක මඟහැරීම සහ උගන්වන ලද පාර ධාවකය
- `default_menu.json` & `static/foods/` — එකම කෑම දෙපාරක් නොමැති සිරිදේවි හෝටලයේ කෑම වර්ග 56 සහ පින්තූර
- `templates/` — `customer.html`, `admin.html`, `kitchen.html`, `table_order.html`, `qr_sheet.html`
- `esp32_firmware/robot_siri_esp32/robot_siri_esp32.ino` — `WiFi No-Sleep` + `<1ms UDP 4210` + Ultrasonic සංවේදක ESP32 කේතය
- `requirements.txt`, `install_autostart.sh`, `update_siri.sh`, `start_siri_live.sh` — ස්වයංක්‍රීය `.venv` සහ `systemd` ස්ථාපන කේත
