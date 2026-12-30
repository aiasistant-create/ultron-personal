// Learn more about Tauri commands at https://tauri.app/develop/calling-rust/

#[cfg(target_os = "windows")]
mod win_controls {
    use std::fs;
    use std::path::{Path, PathBuf};
    use std::process::Command;

    #[link(name = "user32")]
    extern "system" {
        fn keybd_event(b_vk: u8, b_scan: u8, dw_flags: u32, dw_extra_info: usize);
    }

    const KEYEVENTF_KEYUP: u32 = 0x0002;
    const VK_VOLUME_MUTE: u8 = 0xAD;
    const VK_VOLUME_DOWN: u8 = 0xAE;
    const VK_VOLUME_UP: u8 = 0xAF;
    const VK_MEDIA_NEXT_TRACK: u8 = 0xB0;
    const VK_MEDIA_PREV_TRACK: u8 = 0xB1;
    const VK_MEDIA_STOP: u8 = 0xB2;
    const VK_MEDIA_PLAY_PAUSE: u8 = 0xB3;

    fn tap_vk(vk: u8, repeats: u8) {
        for _ in 0..repeats {
            unsafe {
                keybd_event(vk, 0, 0, 0);
                keybd_event(vk, 0, KEYEVENTF_KEYUP, 0);
            }
        }
    }

    pub fn media_control(command: &str, steps: u8) -> Result<String, String> {
        let count = steps.clamp(1, 15);
        match command {
            "play_pause" => tap_vk(VK_MEDIA_PLAY_PAUSE, 1),
            "next_track" => tap_vk(VK_MEDIA_NEXT_TRACK, 1),
            "prev_track" => tap_vk(VK_MEDIA_PREV_TRACK, 1),
            "stop" => tap_vk(VK_MEDIA_STOP, 1),
            "volume_up" => tap_vk(VK_VOLUME_UP, count),
            "volume_down" => tap_vk(VK_VOLUME_DOWN, count),
            "mute" => tap_vk(VK_VOLUME_MUTE, 1),
            _ => return Err(format!("Unsupported media control command: {command}")),
        }
        Ok(format!("Executed media command: {command}"))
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

    fn find_start_menu_shortcut(query: &str) -> Option<PathBuf> {
        let q = query.trim().to_ascii_lowercase();
        if q.is_empty() {
            return None;
        }
        let roots = start_menu_roots();
        let mut shortcuts = Vec::new();
        for root in &roots {
            if root.exists() {
                collect_lnk_files(root, 0, &mut shortcuts);
            }
        }

        let mut best: Option<(u8, usize, PathBuf)> = None;
        for (name, path) in shortcuts {
            let rank = if name == q {
                0
            } else if name.starts_with(&q) || name.contains(&format!(" {q}")) {
                1
            } else if name.contains(&q) {
                2
            } else {
                continue;
            };
            let len = name.len();
            let replace = match &best {
                None => true,
                Some((best_rank, best_len, _)) => rank < *best_rank || (rank == *best_rank && len < *best_len),
            };
            if replace {
                best = Some((rank, len, path));
            }
        }

        let candidate = best.map(|(_, _, p)| p)?;
        let canon = fs::canonicalize(&candidate).ok()?;
        let allowed = roots.iter().any(|r| {
            fs::canonicalize(r)
                .map(|cr| canon.starts_with(&cr))
                .unwrap_or(false)
        });
        if allowed {
            Some(canon)
        } else {
            None
        }
    }

    pub fn launch_app(target: &str) -> Result<String, String> {
        let normalized = target.trim().to_ascii_lowercase();
        if normalized.is_empty() || normalized.len() > 60 {
            return Err("Invalid application target.".to_string());
        }

        match normalized.as_str() {
            "calculator" | "calc" => {
                Command::new("calc.exe").spawn().map_err(|e| e.to_string())?;
                return Ok("Launched Calculator".to_string());
            }
            "notepad" => {
                Command::new("notepad.exe").spawn().map_err(|e| e.to_string())?;
                return Ok("Launched Notepad".to_string());
            }
            "paint" | "mspaint" => {
                Command::new("mspaint.exe").spawn().map_err(|e| e.to_string())?;
                return Ok("Launched Paint".to_string());
            }
            "explorer" | "file explorer" | "files" => {
                Command::new("explorer.exe").spawn().map_err(|e| e.to_string())?;
                return Ok("Launched File Explorer".to_string());
            }
            "settings" | "windows settings" => {
                Command::new("explorer.exe")
                    .arg("ms-settings:")
                    .spawn()
                    .map_err(|e| e.to_string())?;
                return Ok("Launched Windows Settings".to_string());
            }
            "terminal" | "windows terminal" => {
                Command::new("wt.exe").spawn().map_err(|e| e.to_string())?;
                return Ok("Launched Windows Terminal".to_string());
            }
            "store" | "microsoft store" => {
                Command::new("explorer.exe")
                    .arg("ms-windows-store:")
                    .spawn()
                    .map_err(|e| e.to_string())?;
                return Ok("Launched Microsoft Store".to_string());
            }
            "whatsapp" => {
                Command::new("explorer.exe")
                    .arg("whatsapp:")
                    .spawn()
                    .map_err(|e| e.to_string())?;
                return Ok("Launched WhatsApp".to_string());
            }
            "camera" => {
                Command::new("explorer.exe")
                    .arg("microsoft.windows.camera:")
                    .spawn()
                    .map_err(|e| e.to_string())?;
                return Ok("Launched Camera".to_string());
            }
            "clock" => {
                Command::new("explorer.exe")
                    .arg("ms-clock:")
                    .spawn()
                    .map_err(|e| e.to_string())?;
                return Ok("Launched Clock".to_string());
            }
            "photos" => {
                Command::new("explorer.exe")
                    .arg("ms-photos:")
                    .spawn()
                    .map_err(|e| e.to_string())?;
                return Ok("Launched Photos".to_string());
            }
            "spotify" => {
                let appdata = std::env::var_os("APPDATA")
                    .map(PathBuf::from)
                    .map(|p| p.join("Spotify").join("Spotify.exe"));
                if let Some(exe) = appdata.filter(|p| p.exists()) {
                    Command::new(exe).spawn().map_err(|e| e.to_string())?;
                } else {
                    Command::new("explorer.exe")
                        .arg("spotify:")
                        .spawn()
                        .map_err(|e| e.to_string())?;
                }
                return Ok("Launched Spotify".to_string());
            }
            "vscode" | "vs code" | "visual studio code" => {
                let local = std::env::var_os("LOCALAPPDATA")
                    .map(PathBuf::from)
                    .map(|p| p.join("Programs").join("Microsoft VS Code").join("Code.exe"));
                if let Some(exe) = local.filter(|p| p.exists()) {
                    Command::new(exe).spawn().map_err(|e| e.to_string())?;
                    return Ok("Launched VS Code".to_string());
                }
            }
            _ => {}
        }

        if let Some(shortcut) = find_start_menu_shortcut(&normalized) {
            Command::new("explorer.exe")
                .arg(&shortcut)
                .spawn()
                .map_err(|e| e.to_string())?;
            return Ok(format!("Launched Start Menu app: {normalized}"));
        }

        Err(format!(
            "Could not find installed Start Menu app matching '{normalized}'."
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
            _ => None,
        }
    }

    pub fn install_verified_package(package_key: &str) -> Result<String, String> {
        let Some((winget_id, display_name)) = verified_winget_package(package_key) else {
            return Err(format!("Package '{package_key}' is not on the verified WinGet list."));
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
        Command::new("explorer.exe")
            .arg(&uri)
            .spawn()
            .map_err(|e| e.to_string())?;
        Ok(format!("Opened Microsoft Store search for '{trimmed}'."))
    }
}

#[tauri::command]
fn desktop_media_control(command: String, steps: Option<u8>) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return win_controls::media_control(&command, steps.unwrap_or(4));
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (command, steps);
        Err("Desktop media controls are only supported on Windows.".to_string())
    }
}

#[tauri::command]
fn desktop_launch_app(target: String) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return win_controls::launch_app(&target);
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
fn desktop_store_search(query: String) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        return win_controls::open_store_search(&query);
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = query;
        Err("Microsoft Store search is only supported on Windows.".to_string())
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
            desktop_store_search
        ])
        .run(tauri::generate_context!())
        .expect("error while running AMBROSE desktop application");
}
