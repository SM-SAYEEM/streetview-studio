# StreetView Studio v4.1.1 — পূর্ণাঙ্গ ব্যবহারবিধি
**প্রস্তুত করেছেন: Md Sayeem Sheikh**

## ১. নতুন কম্পিউটারে সেটআপ
১. Windows 10/11 (64-bit / x64)-এ চালানোর জন্য v4.1.1 release থেকে প্রি-বিল্ট **[StreetViewStudio.exe](https://github.com/SM-SAYEEM/streetview-studio/releases/download/v4.1.1/StreetViewStudio.exe)** ডাউনলোড করুন।
   > এই unsigned open-source PyInstaller `.exe` প্রথমবার চালু করার সময় Windows SmartScreen-এ “Windows protected your PC” সতর্কতা আসতে পারে। আপনি যদি ফাইলটি [অফিশিয়াল GitHub release](https://github.com/SM-SAYEEM/streetview-studio/releases/tag/v4.1.1) থেকে ডাউনলোড করে থাকেন, তাহলে **More info** নির্বাচন করে **Run anyway** চাপুন। Windows Defender সতর্কতা দেখালে বা ফাইলটি quarantine করলে, Windows Security → **Virus & threat protection** → **Protection history**-তে detection-টি পর্যালোচনা করুন; উৎস নিশ্চিত হওয়ার পরেই **Allow on device** বা **Restore** নির্বাচন করুন। Defender সম্পূর্ণভাবে বন্ধ করবেন না।
২. Source mode চালাতে **Python 3.8 বা নতুন সংস্করণ** ইনস্টল করুন এবং প্রজেক্ট ফোল্ডারে PowerShell খুলে dependency ইনস্টল করুন। `requirements.txt`-এ `streetlevel==0.13.0`-সহ ডেস্কটপ ডাউনলোডারের লাইব্রেরিগুলো আছে:
   ```powershell
   $env:PYFRPC_NOEXT="1"; python -m pip install -r requirements.txt
   ```
৩. Android Termux-এ শুধু আগে থেকে থাকা ট্যুর দেখার জন্য Python Standard Library-ই যথেষ্ট; Android-এ downloader dependency ইনস্টল করার প্রয়োজন নেই। সেটআপের জন্য §১০ দেখুন।

## ২. অ্যাপ চালু ও বন্ধ করা
- **Windows standalone:** `StreetViewStudio.exe`-তে ডাবল-ক্লিক করুন। অ্যাপটি native control window দেখাবে এবং ড্যাশবোর্ড খুলবে।
- **Windows source, control window-সহ:** প্রজেক্ট ফোল্ডারে PowerShell/CMD খুলে `python server.py --window` চালান।
- **Terminal/headless mode:** `Launch_Studio.bat` চালান, অথবা `python server.py --headless` ব্যবহার করুন। পোর্ট 8080 ব্যস্ত থাকলে অন্য পোর্ট নেওয়া হবে এবং নির্বাচিত ঠিকানাটি দেখানো হবে।
- Native control window-এ **Open in Browser** দিয়ে ড্যাশবোর্ড খোলা যায়। **Quit** চাপলে সার্ভার বন্ধ হয়; ডাউনলোড চললে আগে নিশ্চিতকরণ চাওয়া হয়। চলমান অ্যাপ আবার চালালে নতুন সার্ভার না খুলে আগের লোকাল instance খোঁজা হয়।
- বন্ধ করতে control window-এ **Quit** চাপুন, অথবা terminal mode-এ **Ctrl+C** দিন।

## ৩. Python ছাড়া Standalone Windows অ্যাপ তৈরি
- Python থাকা Windows কম্পিউটারে `build_exe.bat` চালান। PyInstaller না থাকলে স্ক্রিপ্টটি ইনস্টল করার চেষ্টা করবে।
- সফল হলে `dist/StreetViewStudio.exe` তৈরি হবে। `.exe` এবং এর পাশের `config.json`/`tours/` একই ফোল্ডারে রাখুন।
- Standalone app-এ native control window ডিফল্ট। Source-এ `--window` দিয়ে সেটি চালু করা যায়; `--headless` দিলে terminal mode-ই ব্যবহৃত হবে।

## ৪. ব্যাকগ্রাউন্ড ও লোগো কাস্টমাইজ
- **লোগো:** `studio/logo.png` পরিবর্তন করে আপনার পছন্দের লোগো রাখুন।
- **ডাইনামিক ব্যাকগ্রাউন্ড:** `studio/backgrounds/` ফোল্ডারে `.jpg`, `.png` বা সমর্থিত ছবি রাখলে সেগুলো স্লাইডশো হিসেবে দেখানো হবে। ফোল্ডার খালি থাকলে সেভ করা ট্যুরের ছবি ব্যবহার করা হবে।

## ৫. নতুন রাস্তার ভিউ স্ক্যান ও ডাউনলোড
১. Google Maps Street View থেকে রাস্তার **শুরুর URL** ও **শেষের URL** কপি করুন। প্রয়োজন হলে মাঝের Via Point যোগ করুন।
২. ড্যাশবোর্ডে ট্যুরের নাম লিখে **Scan & Check Historical Years** চাপুন। স্ক্যান প্রক্রিয়া পথের শুরু ও শেষসহ পাওয়া panorama গুনে দেখায়—শেষের panorama যোগ করতে আলাদা করে **+১** করার প্রয়োজন নেই।
৩. বর্তমান imagery ডাউনলোড করতে **Download Current Imagery** ব্যবহার করুন। ঐতিহাসিক capture পাওয়া গেলে বছর নির্বাচন করে **Download Selected Years** চাপুন।
যদি **Download Current Imagery** মাঝপথে থেমে যায়, ট্যুরে **Resume / Repair**-এর পাশাপাশি **Extend (+)**-ও দেখা যাবে।
৪. Zoom 5 হলো সর্বোচ্চ মানের পছন্দ; তবে প্রতিটি panorama-তে Google-এর দেওয়া সর্বোচ্চ tier পর্যন্তই নামানো যায়। Zoom 5 সাধারণত 13K/16K পর্যন্ত হতে পারে, যদি panorama-তে সেই resolution থাকে। Zoom 4 প্রায় 6K এবং Zoom 3 প্রায় 3K; কম tier-এ জায়গা কম লাগে।
আপনি on-disk tour card-এর **⋯** মেনু থেকে **Edit backup note…** বেছে backup note সেট করতে পারবেন; নোট থাকলে কার্ডে **Backed up ✓** badge দেখা যাবে।

## ৬. ট্যুর লাইব্রেরি, `⋯` মেনু ও Catalog
- লাইব্রেরির search box-এ জায়গার নাম, বছর, route note বা backup note লিখলে সঙ্গে সঙ্গে ফলাফল ফিল্টার হয়। বাংলা অঙ্ক ও ইংরেজি অঙ্ক—দুইভাবেই বছর খুঁজতে পারো। Place group সংকুচিত/খোলা যায়।
- প্রতিটি tour card-এর **⋯** মেনুতে **Trim (−)**, **Offload / Remove from Disk (Keep in Catalog)** এবং **Delete Permanently (Disk + Catalog)** আছে।
- **Trim (−):** ট্যুরের শুরু বা শেষের একটি panorama স্থায়ীভাবে বাদ দেয়; নিশ্চিত না হলে Cancel করুন। অন্তত একটি panorama সবসময় রাখতে হবে। `tour_data.json` বা ছবি হাতে edit/delete করবেন না।
- **Offload:** এই কম্পিউটার থেকে tour folder সরিয়ে দেয়, কিন্তু তার পরিচিতি `tours/catalog.json`-এ রেখে দেয়। Offload করার আগে tour folder অন্য disk বা cloud-এ কপি করে রাখুন। প্রয়োজন হলে dialog-এ backup-এর অবস্থান লিখে রাখতে পারেন।
- **Delete Permanently:** ট্যুরের disk folder ও catalog record—দুটিই মুছে দেয়; এটি ফেরানো যাবে না।
- Offload ও Delete Permanently করতে dialog-এ হুবহু **`DELETE TOUR`** লিখে নিশ্চিত করতে হয়। Offloaded tour-এর জন্য **Remove from Catalog** শুধু catalog entry সরায়; কোনো folder মুছে না।
- হাতে tour folder অন্য জায়গায় সরালে catalog record থাকতে পারে। Export/Import দিয়ে catalog স্থানান্তর বা পুনরুদ্ধার করুন; ট্যুরের `tour_data.json`-এর schema বা contents হাতে বদলানোর প্রয়োজন নেই।

## ৭. Update / Check New Years এবং Catalog Export/Import
- Historical tour card-এর **⋯ → Update / Check New Years** চাপলে সেভ করা route ব্যবহার করে নতুন capture year খোঁজে। Start, Via, End আবার লিখতে হয় না।
- ইতিমধ্যে disk-এ থাকা বা offloaded বছর নতুন করে ডাউনলোডে নেওয়া যায় না; এতে পুরোনো archive overwrite হওয়ার ঝুঁকি থাকে না।
- **Export catalog**-এ ক্লিক করে `catalog.json`-এর JSON backup ডাউনলোড করুন। অন্য Tours Directory-তে **Import catalog…** নির্বাচন করে JSON ফাইল বেছে নিন। Import যাচাই করে record-গুলো merge করে; destination-এর local entries অক্ষত থাকে।
- `catalog.json` সাধারণত Tours Directory-র ভেতরে থাকে। On-disk/offloaded অবস্থা catalog-এ স্থায়ী সত্য হিসেবে লেখা হয় না: folder আছে কি না দেখে অ্যাপ অবস্থা নির্ধারণ করে। Folder আবার কপি করে ফিরিয়ে আনলে tour স্বয়ংক্রিয়ভাবে on-disk হিসেবে দেখা যায়।
- Catalog damaged সতর্কতা এলে অ্যাপ সেটি নীরবে overwrite করে না। Catalog panel-এর **Repair catalog** সেটিকে আলাদা নামে সরিয়ে রাখে; এরপর আবার sync/export/import করতে পারেন।

## ৮. Viewer শর্টকাট
- **W / PageUp:** পরের panorama-তে সামনে যাওয়া
- **S / PageDown:** আগের panorama-তে পেছনে যাওয়া
- **A / D অথবা Left / Right Arrow:** ক্যামেরা বামে / ডানে ঘোরানো
- **Up / Down Arrow:** ক্যামেরা ওপর / নিচে কাত করা
- **Home / End:** প্রথম / শেষ panorama
- **Space:** Autopilot চালু / বন্ধ
- **F:** Fullscreen চালু / বন্ধ
- **+ / = / NumpadAdd:** জুম ইন; **- / NumpadSubtract:** জুম আউট; **0:** ১০০°-এ ফেরত
- **M:** Route mini-map দেখানো / লুকানো
- **N:** Ambient sound চালু / বন্ধ
- **H:** HD / 8K viewing-copy ও master view বদলানো (যেখানে viewing copy আছে)
- **L:** Scenic Look-Around (Sway) চালু / বন্ধ
- **C:** অন্য capture year থাকলে Year Comparison
- **K / `/` / `?`:** shortcut সহায়িকা খোলা / বন্ধ; **Escape:** সহায়িকা বন্ধ
- **Fullscreen ফোনে:** panorama-এর ওপরের অর্ধে দ্রুত দুইবার tap করলে সামনে, নিচের অর্ধে দ্রুত দুইবার tap করলে পেছনে যায়।
- **পরিষ্কার screenshot:** ৫ সেকেন্ড কোনো input না দিলে HUD লুকিয়ে যায়।

## ৯. ব্যাকআপ ও নিরাপদে সংরক্ষণ
- সফটওয়্যার ব্যাকআপে `server.py`, `studio/`, launcher এবং প্রয়োজনীয় project files রাখুন।
- ট্যুর ব্যাকআপে tour folder-সহ `tour_data.json`, ছবি ও sidecar-গুলো কপি করুন। শুধু catalog export ছবি বা tour folder-এর বিকল্প নয়।
- Offload করার আগে folder-এর সম্পূর্ণ কপি cloud/অন্য disk-এ যাচাই করে রাখুন। Offload স্থানীয় folder মুছে দেয়; catalog-এ রাখা backup note-টি কেবল স্মারক।

## ১০. Android Termux-এ Viewer-only ব্যবহার
- Termux-এ `pkg install python` চালান। অ্যাপ ফাইল ও tour folder ফোনে কপি করুন; `config.json`-এ `tours_directory` সঠিক tour folder-এ নির্দেশ করুন।
- অ্যাপ ফোল্ডারে গিয়ে `python server.py --viewer-only` চালান; প্রয়োজনে `bash termux_start.sh` ব্যবহার করুন। Chrome-এ terminal-এ দেখানো `http://localhost:...` ঠিকানাটি খুলুন।
- Viewer-only mode-এ tour দেখা যায়, কিন্তু সব POST/change request বন্ধ থাকে। Downloader বা Windows control window এখানে চালু হয় না।
- দীর্ঘক্ষণ দেখার সময় `termux-wake-lock` ব্যবহার করতে পারেন। কাজ শেষে terminal-এ **Ctrl+C** দিন এবং প্রয়োজনে `termux-wake-unlock` চালান। বিস্তারিত সীমাবদ্ধতা [Termux guide](https://github.com/SM-SAYEEM/streetview-studio/blob/main/docs/TERMUX.md)-এ আছে।
- ফোনের GPU/browser-এর texture limit অনুযায়ী সর্বোচ্চ resolution কমে যেতে পারে; তাই 13K/16K panorama-ও কিছু ফোনে কম detail-এ দেখাতে পারে, তবে tour চলবে।
