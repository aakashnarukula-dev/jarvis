// Prevents an additional console window on Windows in release, DO NOT REMOVE!!
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::process::{Child, Command};
use std::sync::Mutex;

use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Manager, RunEvent, WindowEvent,
};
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

/// Show + focus the main window (used by tray "Show" and the shortcut).
fn show_main(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.set_focus();
    }
}

/// Toggle the main window's visibility (used by the ⌘⇧J global shortcut and tray).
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
            // 1) Spawn the Python backend as a child process.
            app.state::<BackendProcess>().spawn();

            // 2) Register the global show/hide shortcut.
            if let Err(e) = app.global_shortcut().register(toggle_shortcut) {
                eprintln!("[jarvis] failed to register global shortcut: {e}");
            }

            // 3) Build the system tray with Show/Hide + Quit.
            let show_item = MenuItem::with_id(app, "show", "Show / Hide", true, None::<&str>)?;
            let quit_item = MenuItem::with_id(app, "quit", "Quit Jarvis", true, None::<&str>)?;
            let tray_menu = Menu::with_items(app, &[&show_item, &quit_item])?;

            TrayIconBuilder::with_id("main")
                .icon(app.default_window_icon().unwrap().clone())
                .icon_as_template(true)
                .tooltip("Jarvis")
                .menu(&tray_menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "show" => toggle_main(app),
                    "quit" => {
                        app.state::<BackendProcess>().kill();
                        app.exit(0);
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        show_main(tray.app_handle());
                    }
                })
                .build(app)?;

            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { .. } = event {
                // Closing the main window tears down the whole app + backend.
                if window.label() == "main" {
                    window.app_handle().state::<BackendProcess>().kill();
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
