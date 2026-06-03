// Prevents an additional console window on Windows in release, DO NOT REMOVE!!
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::process::{Child, Command};
use std::sync::Mutex;

use tauri::{AppHandle, Manager, RunEvent, WindowEvent};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

/// Absolute path to the venv Python that runs the Jarvis core.
const BACKEND_PYTHON: &str = "/Users/aakashnarukula/Developer/jarvis/.venv/bin/python";
/// Working directory of the Jarvis repo (so `-m jarvis` resolves).
const BACKEND_CWD: &str = "/Users/aakashnarukula/Developer/jarvis";

/// Holds the spawned Python backend child process so we can kill it on exit.
#[derive(Default)]
struct BackendProcess(Mutex<Option<Child>>);

impl BackendProcess {
    /// Spawn `python -m jarvis serve` and stash the handle. Idempotent: if a
    /// live child is already tracked it is left untouched.
    fn spawn(&self) {
        let mut guard = self.0.lock().expect("backend mutex poisoned");
        if guard.is_some() {
            return;
        }
        match Command::new(BACKEND_PYTHON)
            .args(["-m", "jarvis", "serve"])
            .current_dir(BACKEND_CWD)
            .spawn()
        {
            Ok(child) => {
                eprintln!("[jarvis] backend spawned (pid {})", child.id());
                *guard = Some(child);
            }
            Err(e) => {
                eprintln!("[jarvis] failed to spawn backend: {e}");
            }
        }
    }

    /// Kill the backend child if one is running. Safe to call multiple times.
    fn kill(&self) {
        if let Ok(mut guard) = self.0.lock() {
            if let Some(mut child) = guard.take() {
                eprintln!("[jarvis] killing backend (pid {})", child.id());
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

/// Make sure the always-on "Jarvis Voice" agent is running. Opening the single
/// "Jarvis" app should bring up BOTH the GUI and the voice widget — the voice
/// agent is a login LaunchAgent, but if the user quit it we kickstart it here.
#[cfg(target_os = "macos")]
fn ensure_voice_agent() {
    let _ = Command::new("sh")
        .arg("-c")
        .arg("launchctl kickstart gui/$(id -u)/com.jarvis.voice")
        .spawn();
}

/// Toggle the main window's visibility (used by the ⌘⇧J global shortcut).
fn toggle_main(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        match win.is_visible() {
            Ok(true) => {
                let _ = win.hide();
            }
            _ => {
                let _ = win.show();
                let _ = win.set_focus();
            }
        }
    }
}

fn main() {
    // ⌘⇧J on macOS (Super = Cmd), Ctrl+Shift+J elsewhere.
    #[cfg(target_os = "macos")]
    let toggle_shortcut = Shortcut::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyJ);
    #[cfg(not(target_os = "macos"))]
    let toggle_shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::KeyJ);

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if event.state() == ShortcutState::Pressed && shortcut == &toggle_shortcut {
                        toggle_main(app);
                    }
                })
                .build(),
        )
        .manage(BackendProcess::default())
        .setup(move |app| {
            // Dock-less "summoned panel": no dock icon (the menu-bar waveform is
            // the single Jarvis presence). Opened from the menu-bar item / ⌘⇧J.
            #[cfg(target_os = "macos")]
            app.set_activation_policy(tauri::ActivationPolicy::Accessory);

            // 1) Spawn the Python backend as a child process.
            app.state::<BackendProcess>().spawn();

            // 1b) One "Jarvis" = GUI + voice: ensure the voice agent is up too.
            #[cfg(target_os = "macos")]
            ensure_voice_agent();

            // 2) Register the global show/hide shortcut.
            if let Err(e) = app.global_shortcut().register(toggle_shortcut) {
                eprintln!("[jarvis] failed to register global shortcut: {e}");
            }

            // 3) Bring the window to the front (Accessory apps don't auto-activate).
            if let Some(win) = app.get_webview_window("main") {
                let _ = win.show();
                let _ = win.set_focus();
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { .. } = event {
                // Closing the main window tears down the whole app + backend.
                if window.label() == "main" {
                    let app = window.app_handle();
                    app.state::<BackendProcess>().kill();
                    app.exit(0);
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building Jarvis tauri application")
        .run(|app, event| {
            if let RunEvent::ExitRequested { .. } = event {
                // Belt-and-suspenders: ensure the backend is dead on any exit path.
                app.state::<BackendProcess>().kill();
            }
        });
}
