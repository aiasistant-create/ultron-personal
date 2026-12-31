// Learn more about Tauri commands at https://tauri.app/develop/calling-rust/

#[cfg(target_os = "windows")]
mod win_controls {
    use std::ffi::OsStr;
    use std::fs;
    use std::os::windows::ffi::OsStrExt;
    use std::os::windows::process::CommandExt;
    use std::path::{Path, PathBuf};
    use std::process::Command;

    const CREATE_NO_WINDOW: u32 = 0x08000000;
    const KEYEVENTF_EXTENDEDKEY: u32 = 0x0001;
    const KEYEVENTF_KEYUP: u32 = 0x0002;
    const SW_SHOWNORMAL: i32 = 1;
    const GMEM_MOVEABLE: u32 = 0x0002;
    const CF_UNICODETEXT: u32 = 13;

    const VK_MENU: u8 = 0x12;
    const VK_TAB: u8 = 0x09;
    const VK_D: u8 = 0x44;
    const VK_F4: u8 = 0x73;
    const VK_LWIN: u8 = 0x5B;
    const VK_VOLUME_MUTE: u8 = 0xAD;
    const VK_VOLUME_DOWN: u8 = 0xAE;
    const VK_VOLUME_UP: u8 = 0xAF;
    const VK_MEDIA_NEXT_TRACK: u8 = 0xB0;
    const VK_MEDIA_PREV_TRACK: u8 = 0xB1;
    const VK_MEDIA_PLAY_PAUSE: u8 = 0xB3;

    #[repr(C)]
    struct SystemPowerStatus {
        ac_line_status: u8,
        battery_flag: u8,
        battery_life_percent: u8,
        system_status_flag: u8,
        battery_life_time: u32,
        battery_full_life_time: u32,
    }

    #[repr(C)]
    struct MemoryStatusEx {
        dw_length: u32,
        dw_memory_load: u32,
        ull_total_phys: u64,
        ull_avail_phys: u64,
        ull_total_page_file: u64,
        ull_avail_page_file: u64,
        ull_total_virtual: u64,
        ull_avail_virtual: u64,
        ull_avail_extended_virtual: u64,
    }

    #[link(name = "user32")]
    extern "system" {
        fn keybd_event(b_vk: u8, b_scan: u8, dw_flags: u32, dw_extra_info: usize);
        fn LockWorkStation() -> i32;
        fn OpenClipboard(hwnd: usize) -> i32;
        fn EmptyClipboard() -> i32;
        fn SetClipboardData(u_format: u32, h_mem: usize) -> usize;
        fn CloseClipboard() -> i32;
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn GetSystemPowerStatus(lp_system_power_status: *mut SystemPowerStatus) -> i32;
        fn GlobalMemoryStatusEx(lp_buffer: *mut MemoryStatusEx) -> i32;
        fn GlobalAlloc(u_flags: u32, dw_bytes: usize) -> usize;
        fn GlobalLock(h_mem: usize) -> *mut u16;
        fn GlobalUnlock(h_mem: usize) -> i32;
        fn GlobalFree(h_mem: usize) -> usize;
    }

    #[link(name = "shell32")]
    extern "system" {
        fn ShellExecuteW(
            hwnd: usize,
            lp_operation: *const u16,
            lp_file: *const u16,
            lp_parameters: *const u16,
            lp_directory: *const u16,
            n_show_cmd: i32,
        ) -> isize;
    }

    fn to_wide_null(s: &str) -> Vec<u16> {
        OsStr::new(s).encode_wide().chain(Some(0)).collect()
    }

    fn shell_open(target: &str) -> Result<(), String> {
        let op = to_wide_null("open");
        let file = to_wide_null(target);
        let hinst = unsafe {
            ShellExecuteW(
                0,
                op.as_ptr(),
                file.as_ptr(),
                std::ptr::null(),
                std::ptr::null(),
                SW_SHOWNORMAL,
            )
        };
        if hinst > 32 {
            Ok(())
        } else {
            Err(format!("Windows shell failed to open target (code {hinst})."))
        }
    }

    fn tap_vk(vk: u8, repeats: u8) {
        for _ in 0..repeats {
            unsafe {
                keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY, 0);
                keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0);
            }
        }
    }

    fn tap_combo(modifier_vk: u8, key_vk: u8) {
        unsafe {
            keybd_event(modifier_vk, 0, 0, 0);
            keybd_event(key_vk, 0, 0, 0);
            keybd_event(key_vk, 0, KEYEVENTF_KEYUP, 0);
            keybd_event(modifier_vk, 0, KEYEVENTF_KEYUP, 0);
        }
    }

    pub fn media_control(command: &str, steps: u8) -> Result<String, String> {
        let count = steps.clamp(1, 15);
        match command {
            // Browsers (Chrome/Edge/YouTube) pause reliably on VK_MEDIA_PLAY_PAUSE;
            // map both "play_pause" and "stop" to it for dependable stop/pause behavior.
            "play_pause" | "stop" => tap_vk(VK_MEDIA_PLAY_PAUSE, 1),
            "next_track" => tap_vk(VK_MEDIA_NEXT_TRACK, 1),
            "prev_track" => tap_vk(VK_MEDIA_PREV_TRACK, 1),
            "volume_up" => tap_vk(VK_VOLUME_UP, count),
            "volume_down" => tap_vk(VK_VOLUME_DOWN, count),
            "mute" => tap_vk(VK_VOLUME_MUTE, 1),
            _ => return Err(format!("Unsupported media control command: {command}")),
        }
        Ok(format!("Executed media command: {command}"))
    }

    fn strip_verbatim_prefix(path: &Path) -> String {
        let s = path.to_string_lossy();
        s.strip_prefix(r"\\?\").unwrap_or(&s).to_string()
    }

    fn start_menu_roots() -> Vec<PathBuf> {
        let mut roots = Vec::new();
        if let Some(pd) = std::env::var_os("ProgramData") {
            roots.push(
                PathBuf::from(pd)
                    .join("Microsoft")
                    .join("Windows")
                    .join("Start Menu")
                    .join("Programs"),
            );
        }
        if let Some(ad) = std::env::var_os("APPDATA") {
            roots.push(
                PathBuf::from(ad)
                    .join("Microsoft")
                    .join("Windows")
                    .join("Start Menu")
                    .join("Programs"),
            );
        }
        roots
    }

    fn collect_lnk_files(dir: &Path, depth: usize, out: &mut Vec<(String, PathBuf)>) {
        if depth > 4 {
            return;
        }
        let Ok(entries) = fs::read_dir(dir) else {
            return;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                collect_lnk_files(&path, depth + 1, out);
                continue;
            }
            let is_lnk = path
                .extension()
                .and_then(|e| e.to_str())
                .map(|e| e.eq_ignore_ascii_case("lnk"))
                .unwrap_or(false);
            if !is_lnk {
                continue;
            }
            if let Some(stem) = path.file_stem().and_then(|s| s.to_str()) {
                let lower = stem.to_ascii_lowercase();
                if lower.contains("uninstall")
                    || lower.contains("remove ")
                    || lower.contains("installer")
                    || lower.contains("readme")
                {
                    continue;
                }
                out.push((lower, path));
            }
        }
    }

    fn pick_best_match<T>(query: &str, candidates: Vec<(String, T)>) -> Option<(String, T)> {
        let q = query.trim().to_ascii_lowercase();
        if q.is_empty() {
            return None;
        }
        let mut best: Option<(u8, usize, String, T)> = None;
        for (name, val) in candidates {
            let lower = name.to_ascii_lowercase();
            let rank = if lower == q {
                0
            } else if lower.starts_with(&q) || lower.contains(&format!(" {q}")) {
                1
            } else if lower.contains(&q) {
                2
            } else {
                continue;
            };
            let len = lower.len();
            let replace = match &best {
                None => true,
                Some((br, bl, _, _)) => rank < *br || (rank == *br && len < *bl),
            };
            if replace {
                best = Some((rank, len, name, val));
            }
        }
        best.map(|(_, _, name, val)| (name, val))
    }

    fn find_start_menu_shortcut(query: &str) -> Option<String> {
        let roots = start_menu_roots();
        let mut shortcuts = Vec::new();
        for root in &roots {
            if root.exists() {
                collect_lnk_files(root, 0, &mut shortcuts);
            }
        }
        let (_, candidate) = pick_best_match(query, shortcuts)?;
        let canon = fs::canonicalize(&candidate).ok()?;
        let allowed = roots.iter().any(|r| {
            fs::canonicalize(r)
                .map(|cr| canon.starts_with(&cr))
                .unwrap_or(false)
        });
        if allowed {
            Some(strip_verbatim_prefix(&canon))
        } else {
            None
        }
    }

    fn is_safe_app_id(app_id: &str) -> bool {
        !app_id.is_empty()
            && app_id.len() <= 200
            && !app_id.contains("..")
            && app_id.chars().all(|c| {
                c.is_ascii_alphanumeric()
                    || matches!(c, '.' | '_' | '-' | '!' | '\\' | '{' | '}' | ':' | ' ')
            })
    }

    fn find_windows_start_app(query: &str) -> Option<(String, String)> {
        // Static zero-input PowerShell enumeration of Start Menu & UWP AppsFolder entries.
        let output = Command::new("powershell.exe")
            .args([
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-StartApps | ForEach-Object { \"$($_.Name)`t$($_.AppID)\" }",
            ])
            .creation_flags(CREATE_NO_WINDOW)
            .output()
            .ok()?;

        if !output.status.success() {
            return None;
        }
        let text = String::from_utf8_lossy(&output.stdout);
        let mut apps = Vec::new();
        for line in text.lines() {
            let Some((name, app_id)) = line.split_once('\t') else {
                continue;
            };
            let lower = name.trim().to_ascii_lowercase();
            let clean_id = app_id.trim();
            if lower.is_empty()
                || lower.contains("uninstall")
                || lower.contains("installer")
                || !is_safe_app_id(clean_id)
            {
                continue;
            }
            apps.push((name.trim().to_string(), clean_id.to_string()));
        }
        pick_best_match(query, apps)
    }

    pub fn launch_app(target: &str) -> Result<String, String> {
        let normalized = target.trim().to_ascii_lowercase();
        if normalized.is_empty() || normalized.len() > 60 {
            return Err("Invalid application target.".to_string());
        }

        // 1. Direct built-in Windows tools & common URIs
        let direct_target: Option<(&str, &str)> = match normalized.as_str() {
            "calculator" | "calc" => Some(("calc.exe", "Calculator")),
            "notepad" => Some(("notepad.exe", "Notepad")),
            "paint" | "mspaint" => Some(("mspaint.exe", "Paint")),
            "explorer" | "file explorer" | "files" => Some(("explorer.exe", "File Explorer")),
            "settings" | "windows settings" => Some(("ms-settings:", "Windows Settings")),
            "terminal" | "windows terminal" => Some(("wt.exe", "Windows Terminal")),
            "store" | "microsoft store" => Some(("ms-windows-store:", "Microsoft Store")),
            "camera" => Some(("microsoft.windows.camera:", "Camera")),
            "clock" => Some(("ms-clock:", "Clock")),
            "photos" => Some(("ms-photos:", "Photos")),
            "task manager" | "taskmgr" => Some(("taskmgr.exe", "Task Manager")),
            "control panel" => Some(("control.exe", "Control Panel")),
            "device manager" => Some(("devmgmt.msc", "Device Manager")),
            _ => None,
        };
        if let Some((cmd, label)) = direct_target {
            shell_open(cmd)?;
            return Ok(format!("Launched {label}"));
        }

        // 2. Installed Windows Apps (UWP / Microsoft Store / Classic EXE via Get-StartApps)
        if let Some((matched_name, app_id)) = find_windows_start_app(&normalized) {
            let apps_folder_uri = format!("shell:AppsFolder\\{app_id}");
            if shell_open(&apps_folder_uri).is_ok() {
                return Ok(format!("Launched {matched_name}"));
            }
        }

        // 3. Fallback: Start Menu .lnk shortcut (with \\?\ stripped)
        if let Some(shortcut_path) = find_start_menu_shortcut(&normalized) {
            shell_open(&shortcut_path)?;
            return Ok(format!("Launched Start Menu app: {normalized}"));
        }

        Err(format!(
            "Could not find installed Windows app matching '{normalized}'."
        ))
    }

    fn verified_winget_package(key: &str) -> Option<(&'static str, &'static str)> {
        match key {
            "vlc" => Some(("VideoLAN.VLC", "VLC Media Player")),
            "chrome" => Some(("Google.Chrome", "Google Chrome")),
            "telegram" => Some(("Telegram.TelegramDesktop", "Telegram Desktop")),
            "discord" => Some(("Discord.Discord", "Discord")),
            "zoom" => Some(("Zoom.Zoom", "Zoom Workplace")),
            "7zip" => Some(("7zip.7zip", "7-Zip")),
            "notepad++" => Some(("Notepad++.Notepad++", "Notepad++")),
            "vscode" => Some(("Microsoft.VisualStudioCode", "Visual Studio Code")),
            "obs" => Some(("OBSProject.OBSStudio", "OBS Studio")),
            "git" => Some(("Git.Git", "Git")),
            "python" => Some(("Python.Python.3.12", "Python 3.12")),
            "spotify" => Some(("Spotify.Spotify", "Spotify")),
            "brave" => Some(("Brave.Brave", "Brave Browser")),
            "whatsapp" => Some(("9NKSQGP7F2NH", "WhatsApp")),
            "notion" => Some(("Notion.Notion", "Notion")),
            "postman" => Some(("Postman.Postman", "Postman")),
            "winrar" => Some(("RARLab.WinRAR", "WinRAR")),
            "firefox" => Some(("Mozilla.Firefox", "Mozilla Firefox")),
            _ => None,
        }
    }

    pub fn install_verified_package(package_key: &str) -> Result<String, String> {
        let Some((winget_id, display_name)) = verified_winget_package(package_key) else {
            return Err(format!(
                "Package '{package_key}' is not on the verified WinGet list."
            ));
        };

        let output = Command::new("winget.exe")
            .args([
                "install",
                "--id",
                winget_id,
                "--exact",
                "--source",
                "winget",
                "--accept-source-agreements",
                "--accept-package-agreements",
            ])
            .creation_flags(CREATE_NO_WINDOW)
            .output()
            .map_err(|e| format!("Failed to start winget.exe: {e}"))?;

        if output.status.success() {
            Ok(format!("{display_name} installed successfully via WinGet."))
        } else {
            let err_msg = String::from_utf8_lossy(&output.stdout).trim().to_string();
            let detail = if err_msg.is_empty() {
                format!("WinGet exited with status {}", output.status)
            } else {
                err_msg.chars().take(180).collect()
            };
            Err(format!("Install note for {display_name}: {detail}"))
        }
    }

    pub fn open_store_search(query: &str) -> Result<String, String> {
        let clean: String = query
            .chars()
            .filter(|c| c.is_ascii_alphanumeric() || matches!(c, ' ' | '-' | '_'))
            .take(60)
            .collect();
        let trimmed = clean.trim();
        if trimmed.is_empty() {
            return Err("Invalid Microsoft Store search query.".to_string());
        }
        let encoded = trimmed.replace(' ', "%20");
        let uri = format!("ms-windows-store://search/?query={encoded}");
        shell_open(&uri)?;
        Ok(format!("Opened Microsoft Store search for '{trimmed}'."))
    }

    pub fn create_and_open_file(
        filename: &str,
        content: &str,
        open_after: bool,
    ) -> Result<String, String> {
        let trimmed = filename.trim();
        if trimmed.is_empty()
            || trimmed.len() > 64
            || trimmed.contains("..")
            || trimmed.contains('/')
            || trimmed.contains('\\')
        {
            return Err("Invalid file name.".to_string());
        }
        let lower = trimmed.to_ascii_lowercase();
        let allowed_ext = lower.ends_with(".csv")
            || lower.ends_with(".txt")
            || lower.ends_with(".md")
            || lower.ends_with(".json");
        if !allowed_ext {
            return Err("Only .csv, .txt, .md, and .json documents are permitted.".to_string());
        }
        if content.len() > 65536 {
            return Err("Document content exceeds 64 KB limit.".to_string());
        }

        let home = std::env::var_os("USERPROFILE").ok_or("USERPROFILE not found")?;
        let base_dir = PathBuf::from(home).join("Documents").join("ULTRON");
        fs::create_dir_all(&base_dir).map_err(|e| format!("Failed creating ULTRON folder: {e}"))?;

        let target_path = base_dir.join(trimmed);
        let mut bytes: Vec<u8> = Vec::new();
        if lower.ends_with(".csv") {
            // UTF-8 BOM so Microsoft Excel opens columns and Unicode cleanly
            bytes.extend_from_slice(&[0xEF, 0xBB, 0xBF]);
        }
        bytes.extend_from_slice(content.as_bytes());
        fs::write(&target_path, &bytes).map_err(|e| format!("Failed writing file: {e}"))?;

        let canon = fs::canonicalize(&target_path).map_err(|e| e.to_string())?;
        let canon_base = fs::canonicalize(&base_dir).map_err(|e| e.to_string())?;
        if !canon.starts_with(&canon_base) {
            return Err("Path validation failed.".to_string());
        }
        let clean_path = strip_verbatim_prefix(&canon);
        if open_after {
            shell_open(&clean_path)?;
        }
        Ok(format!("Saved to {clean_path}"))
    }

    fn copy_to_windows_clipboard(text: &str) -> Result<String, String> {
        let wide = to_wide_null(text);
        let byte_len = wide.len() * std::mem::size_of::<u16>();
        unsafe {
            if OpenClipboard(0) == 0 {
                return Err("Could not open Windows clipboard.".to_string());
            }
            EmptyClipboard();
            let hmem = GlobalAlloc(GMEM_MOVEABLE, byte_len);
            if hmem == 0 {
                CloseClipboard();
                return Err("Clipboard allocation failed.".to_string());
            }
            let ptr = GlobalLock(hmem);
            if ptr.is_null() {
                GlobalFree(hmem);
                CloseClipboard();
                return Err("Clipboard lock failed.".to_string());
            }
            std::ptr::copy_nonoverlapping(wide.as_ptr(), ptr, wide.len());
            GlobalUnlock(hmem);
            if SetClipboardData(CF_UNICODETEXT, hmem) == 0 {
                GlobalFree(hmem);
                CloseClipboard();
                return Err("Failed setting clipboard text.".to_string());
            }
            CloseClipboard();
        }
        Ok("Copied text to Windows clipboard.".to_string())
    }

    fn get_battery_and_ram_summary() -> Result<String, String> {
        let mut pwr = SystemPowerStatus {
            ac_line_status: 255,
            battery_flag: 0,
            battery_life_percent: 255,
            system_status_flag: 0,
            battery_life_time: 0,
            battery_full_life_time: 0,
        };
        let mut mem = MemoryStatusEx {
            dw_length: std::mem::size_of::<MemoryStatusEx>() as u32,
            dw_memory_load: 0,
            ull_total_phys: 0,
            ull_avail_phys: 0,
            ull_total_page_file: 0,
            ull_avail_page_file: 0,
            ull_total_virtual: 0,
            ull_avail_virtual: 0,
            ull_avail_extended_virtual: 0,
        };
        let pwr_ok = unsafe { GetSystemPowerStatus(&mut pwr as *mut SystemPowerStatus) } != 0;
        let mem_ok = unsafe { GlobalMemoryStatusEx(&mut mem as *mut MemoryStatusEx) } != 0;

        let bat_str = if pwr_ok && pwr.battery_life_percent <= 100 {
            let ac = match pwr.ac_line_status {
                1 => "Plugged in",
                0 => "On Battery",
                _ => "Unknown",
            };
            format!("Battery: {}% ({ac})", pwr.battery_life_percent)
        } else {
            "Battery: AC / N/A".to_string()
        };

        let ram_str = if mem_ok && mem.ull_total_phys > 0 {
            let total_gb = mem.ull_total_phys as f64 / (1024.0 * 1024.0 * 1024.0);
            let used_gb = (mem.ull_total_phys - mem.ull_avail_phys) as f64 / (1024.0 * 1024.0 * 1024.0);
            format!("RAM: {used_gb:.1} / {total_gb:.1} GB ({}%)", mem.dw_memory_load)
        } else {
            "RAM: unavailable".to_string()
        };

        Ok(format!("{bat_str} • {ram_str}"))
    }

    fn adjust_brightness(delta: i32) -> Result<String, String> {
        let script = if delta >= 0 {
            "$b=(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness; $n=[Math]::Min(100,$b+15); (Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods).WmiSetBrightness(1,$n); $n"
        } else {
            "$b=(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness; $n=[Math]::Max(10,$b-15); (Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods).WmiSetBrightness(1,$n); $n"
        };
        let out = Command::new("powershell.exe")
            .args(["-NoProfile", "-NonInteractive", "-Command", script])
            .creation_flags(CREATE_NO_WINDOW)
            .output()
            .map_err(|e| e.to_string())?;
        if out.status.success() {
            let val = String::from_utf8_lossy(&out.stdout).trim().to_string();
            Ok(format!("Display brightness set to {val}%"))
        } else {
            Err("Brightness adjustment is not supported on this display.".to_string())
        }
    }

    fn get_system_diagnostics() -> Result<String, String> {
        let base = get_battery_and_ram_summary()?;
        let script = "$d=Get-PSDrive -Name C -ErrorAction SilentlyContinue; $free=[math]::Round($d.Free/1GB,1); $tot=[math]::Round(($d.Used+$d.Free)/1GB,1); $ssid=(netsh wlan show interfaces | Select-String '^\\s*SSID\\s*:\\s*(.+)$' | ForEach-Object { $_.Matches[0].Groups[1].Value.Trim() } | Select-Object -First 1); \"Disk C: $free / $tot GB free | Wi-Fi: $(if($ssid){$ssid}else{'Ethernet / Disconnected'})\"";
        let extra = Command::new("powershell.exe")
            .args(["-NoProfile", "-NonInteractive", "-Command", script])
            .creation_flags(CREATE_NO_WINDOW)
            .output()
            .ok()
            .filter(|o| o.status.success())
            .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
            .filter(|s| !s.is_empty());
        Ok(match extra {
            Some(info) => format!("{base} • {info}"),
            None => base,
        })
    }

    fn open_user_folder(sub: Option<&str>) -> Result<String, String> {
        let home = std::env::var_os("USERPROFILE").ok_or("USERPROFILE not found")?;
        let mut target = PathBuf::from(home);
        if let Some(rel) = sub {
            for part in rel.split('/') {
                target = target.join(part);
            }
        }
        fs::create_dir_all(&target).map_err(|e| format!("Failed opening folder: {e}"))?;
        let s = target.to_string_lossy().to_string();
        shell_open(&s)?;
        Ok(format!("Opened {s}"))
    }

    pub fn system_action(action: &str, text: Option<&str>) -> Result<String, String> {
        match action {
            "battery_status" => get_battery_and_ram_summary(),
            "system_diagnostics" => get_system_diagnostics(),
            "brightness_up" => adjust_brightness(15),
            "brightness_down" => adjust_brightness(-15),
            "screenshot" => {
                shell_open("ms-screenclip:")?;
                Ok("Opened Windows Snipping Tool.".to_string())
            }
            "minimize_all" => {
                tap_combo(VK_LWIN, VK_D);
                Ok("Minimized all windows (Show Desktop).".to_string())
            }
            "switch_window" => {
                tap_combo(VK_MENU, VK_TAB);
                Ok("Switched active window.".to_string())
            }
            "task_view" => {
                tap_combo(VK_LWIN, VK_TAB);
                Ok("Opened Windows Task View.".to_string())
            }
            "close_window" => {
                tap_combo(VK_MENU, VK_F4);
                Ok("Sent close window command (Alt+F4).".to_string())
            }
            "task_manager" => {
                shell_open("taskmgr.exe")?;
                Ok("Opened Windows Task Manager.".to_string())
            }
            "open_wifi_settings" => {
                shell_open("ms-settings:network-wifi")?;
                Ok("Opened Wi-Fi Settings.".to_string())
            }
            "open_bluetooth_settings" => {
                shell_open("ms-settings:bluetooth")?;
                Ok("Opened Bluetooth Settings.".to_string())
            }
            "open_sound_settings" => {
                shell_open("ms-settings:sound")?;
                Ok("Opened Sound Settings.".to_string())
            }
            "open_display_settings" => {
                shell_open("ms-settings:display")?;
                Ok("Opened Display Settings.".to_string())
            }
            "open_downloads" => open_user_folder(Some("Downloads")),
            "open_documents" => open_user_folder(Some("Documents")),
            "open_desktop_folder" => open_user_folder(Some("Desktop")),
            "open_ultron_folder" => open_user_folder(Some("Documents/ULTRON")),
            "copy_text" => copy_to_windows_clipboard(text.unwrap_or("")),
            "lock_screen" => {
                let res = unsafe { LockWorkStation() };
                if res != 0 {
                    Ok("PC screen locked.".to_string())
                } else {
                    Err("Failed to lock screen.".to_string())
                }
            }
            "sleep_pc" => {
                Command::new("rundll32.exe")
                    .args(["powrprof.dll,SetSuspendState", "0,1,0"])
                    .creation_flags(CREATE_NO_WINDOW)
                    .spawn()
                    .map_err(|e| format!("Failed initiating PC sleep: {e}"))?;
                Ok("Putting PC to sleep.".to_string())
            }
            "restart_pc" => {
                Command::new("shutdown.exe")
                    .args(["/r", "/t", "5"])
                    .creation_flags(CREATE_NO_WINDOW)
                    .spawn()
                    .map_err(|e| format!("Failed scheduling restart: {e}"))?;
                Ok("PC restart initiated (5s).".to_string())
            }
            "shutdown_pc" => {
                Command::new("shutdown.exe")
                    .args(["/s", "/t", "10"])
                    .creation_flags(CREATE_NO_WINDOW)
                    .spawn()
                    .map_err(|e| format!("Failed scheduling shutdown: {e}"))?;
                Ok("PC shutdown initiated (10s).".to_string())
            }
            _ => Err(format!("Unsupported system action: {action}")),
        }
    }
}

#[tauri::command]
async fn desktop_media_control(command: String, steps: Option<u8>) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return tauri::async_runtime::spawn_blocking(move || {
            win_controls::media_control(&command, steps.unwrap_or(4))
        })
        .await
        .map_err(|e| e.to_string())?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (command, steps);
        Err("Desktop media controls are only supported on Windows.".to_string())
    }
}

#[tauri::command]
async fn desktop_launch_app(target: String) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return tauri::async_runtime::spawn_blocking(move || win_controls::launch_app(&target))
            .await
            .map_err(|e| e.to_string())?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = target;
        Err("Desktop app launching is only supported on Windows.".to_string())
    }
}

#[tauri::command]
async fn desktop_install_app(target: String) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return tauri::async_runtime::spawn_blocking(move || {
            win_controls::install_verified_package(&target)
        })
        .await
        .map_err(|e| e.to_string())?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = target;
        Err("WinGet installation is only supported on Windows.".to_string())
    }
}

#[tauri::command]
async fn desktop_store_search(query: String) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return tauri::async_runtime::spawn_blocking(move || {
            win_controls::open_store_search(&query)
        })
        .await
        .map_err(|e| e.to_string())?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = query;
        Err("Microsoft Store search is only supported on Windows.".to_string())
    }
}

#[tauri::command]
async fn desktop_create_and_open_file(
    filename: String,
    content: String,
    open_after: bool,
) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return tauri::async_runtime::spawn_blocking(move || {
            win_controls::create_and_open_file(&filename, &content, open_after)
        })
        .await
        .map_err(|e| e.to_string())?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (filename, content, open_after);
        Err("Local file creation is only supported on Windows.".to_string())
    }
}

#[tauri::command]
async fn desktop_system_action(sys_action: String, text: Option<String>) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return tauri::async_runtime::spawn_blocking(move || {
            win_controls::system_action(&sys_action, text.as_deref())
        })
        .await
        .map_err(|e| e.to_string())?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (sys_action, text);
        Err("Windows system actions are only supported on Windows.".to_string())
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            desktop_media_control,
            desktop_launch_app,
            desktop_install_app,
            desktop_store_search,
            desktop_create_and_open_file,
            desktop_system_action
        ])
        .run(tauri::generate_context!())
        .expect("error while running AMBROSE desktop application");
}
