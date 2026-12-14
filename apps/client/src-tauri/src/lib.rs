#[tauri::command]
fn open_download(url: String) -> Result<(), String> {
    // No shell interpolation; only a validated HTTPS address reaches the OS browser.
    let parsed = tauri::Url::parse(&url).map_err(|_| "下载地址无效")?;
    if parsed.scheme() != "https" || parsed.host_str().is_none() || !parsed.username().is_empty() {
        return Err("仅允许 HTTPS 下载地址".into());
    }
    #[cfg(target_os = "windows")]
    let result = std::process::Command::new("rundll32.exe").args(["url.dll,FileProtocolHandler", parsed.as_str()]).spawn();
    #[cfg(target_os = "macos")]
    let result = std::process::Command::new("open").arg(parsed.as_str()).spawn();
    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    let result = std::process::Command::new("xdg-open").arg(parsed.as_str()).spawn();
    result.map(|_| ()).map_err(|_| "无法打开浏览器，请联系客服获取安装包".into())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![open_download])
        .run(tauri::generate_context!())
        .expect("error while running MembershipPoints client");
}
