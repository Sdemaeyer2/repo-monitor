// Repo Monitor: a small macOS app that shows the local dashboard in its own window.
// It starts server.py (from the repo-monitor folder) if it is not already running,
// and stops it again on quit if it started it. Built by mac/build.sh.
import Cocoa
import WebKit

let port = 8765
let url = URL(string: "http://localhost:\(port)/")!
// Folder holding server.py, set at build time in Info.plist (RMFolder).
let folder = Bundle.main.object(forInfoDictionaryKey: "RMFolder") as? String ?? ""
let python = Bundle.main.object(forInfoDictionaryKey: "RMPython") as? String ?? "/usr/bin/python3"

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var server: Process?

    func applicationDidFinishLaunching(_ note: Notification) {
        buildMenu()
        web = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        web.navigationDelegate = self
        web.uiDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Repo Monitor"
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("RepoMonitorWindow")
        window.makeKeyAndOrderFront(nil)
        web.loadHTMLString("<body style='font:15px -apple-system;color:#888;padding:40px'>Repo Monitor start…</body>", baseURL: nil)

        isUp { up in
            if !up { self.startServer() }
            self.waitAndLoad(tries: 60)
        }
    }

    // ---- server

    func isUp(_ done: @escaping (Bool) -> Void) {
        var req = URLRequest(url: url); req.timeoutInterval = 1
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            let ok = (resp as? HTTPURLResponse)?.statusCode == 200
            DispatchQueue.main.async { done(ok) }
        }.resume()
    }

    func startServer() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: python)
        p.arguments = [folder + "/server.py", "--no-open"]
        p.currentDirectoryURL = URL(fileURLWithPath: folder)
        // Apps started from the Dock get a bare PATH; gh and git live here.
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        p.environment = env
        do { try p.run(); server = p } catch { showError("Kon server.py niet starten: \(error)") }
    }

    func waitAndLoad(tries: Int) {
        isUp { up in
            if up { self.web.load(URLRequest(url: url)) }
            else if tries > 0 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.waitAndLoad(tries: tries - 1) }
            } else {
                self.showError("De server reageert niet op poort \(port). Staat server.py nog in \(folder)?")
            }
        }
    }

    func showError(_ msg: String) {
        web.loadHTMLString("<body style='font:15px -apple-system;padding:40px'><b>Repo Monitor</b><p>\(msg)</p></body>", baseURL: nil)
    }

    func applicationWillTerminate(_ note: Notification) { server?.terminate() }
    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    // ---- links to GitHub open in the default browser

    func webView(_ w: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = action.request.url, u.host != "localhost", u.scheme?.hasPrefix("http") == true {
            NSWorkspace.shared.open(u); decisionHandler(.cancel)
        } else { decisionHandler(.allow) }
    }

    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if let u = action.request.url { NSWorkspace.shared.open(u) }
        return nil
    }

    // ---- menu

    @objc func reload() { web.reload() }

    func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Vernieuw venster", action: #selector(reload), keyEquivalent: "r")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Verberg Repo Monitor", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Stop Repo Monitor", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        let editItem = NSMenuItem(); main.addItem(editItem)
        let edit = NSMenu(title: "Wijzig")
        edit.addItem(withTitle: "Knip", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Kopieer", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Plak", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Selecteer alles", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit

        let winItem = NSMenuItem(); main.addItem(winItem)
        let win = NSMenu(title: "Venster")
        win.addItem(withTitle: "Minimaliseer", action: #selector(NSWindow.miniaturize(_:)), keyEquivalent: "m")
        win.addItem(withTitle: "Sluit", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        winItem.submenu = win
        NSApp.mainMenu = main
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
