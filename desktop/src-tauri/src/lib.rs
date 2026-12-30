// Learn more about Tauri commands at https://tauri.app/develop/calling-rust/

#[cfg(target_os = "windows")]
mod win_controls {
    use std::path::PathBuf;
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

    pub fn launch_app(target: &str) -> Result<String, String> {
        match target {
            "calculator" => {
                Command::new("calc.exe").spawn().map_err(|e| e.to_string())?;
            }
            "notepad" => {
                Command::new("notepad.exe").spawn().map_err(|e| e.to_string())?;
            }
            "paint" => {
                Command::new("mspaint.exe").spawn().map_err(|e| e.to_string())?;
            }
            "explorer" => {
                Command::new("explorer.exe").spawn().map_err(|e| e.to_string())?;
            }
            "settings" => {
                Command::new("explorer.exe")
                    .arg("ms-settings:")
                    .spawn()
                    .map_err(|e| e.to_string())?;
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
            }
            "vscode" => {
                let local = std::env::var_os("LOCALAPPDATA")
                    .map(PathBuf::from)
                    .map(|p| p.join("Programs").join("Microsoft VS Code").join("Code.exe"));
                if let Some(exe) = local.filter(|p| p.exists()) {
                    Command::new(exe).spawn().map_err(|e| e.to_string())?;
                } else {
                    return Err("VS Code desktop executable was not found.".to_string());
                }
            }
            _ => return Err(format!("Application not on allowlist: {target}")),
        }
        Ok(format!("Launched app: {target}"))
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

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            desktop_media_control,
            desktop_launch_app
        ])
        .run(tauri::generate_context!())
        .expect("error while running AMBROSE desktop application");
}
