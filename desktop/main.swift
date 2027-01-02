import Cocoa
import UniformTypeIdentifiers
import WebKit

@MainActor
final class Desktop: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    private let testing = CommandLine.arguments.contains("--smoke-test")
    private let service = Process()
    private let web = WKWebView()
    private let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1150, height: 800),
                                  styleMask: [.titled, .closable, .resizable, .miniaturizable],
                                  backing: .buffered, defer: false)
    private var origin: URL?
    private var quitting = false
    private var runs: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Adv Detection/runs")
    }
    private var model: String? {
        guard let path = UserDefaults.standard.string(forKey: "localModel"),
              FileManager.default.isReadableFile(atPath: path) else { return nil }
        return path
    }

    private func alert(_ text: String) {
        let dialog = NSAlert()
        dialog.messageText = text
        dialog.runModal()
    }

    @objc func chooseModel() {
        let panel = NSOpenPanel()
        panel.message = "Choose a trusted local ChatML GGUF file. Cancel to review runs without a model."
        panel.allowedContentTypes = [UTType(filenameExtension: "gguf")!]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        guard let file = try? FileHandle(forReadingFrom: url) else {
            alert("Could not read this model.")
            return
        }
        defer { try? file.close() }
        guard (try? file.read(upToCount: 4)) == Data("GGUF".utf8) else {
            alert("The file does not have a GGUF header.")
            return
        }
        UserDefaults.standard.set(url.path, forKey: "localModel")
        if service.isRunning { alert("The new model will be used next time you open Adv Detection.") }
    }

    @objc func showRuns() { NSWorkspace.shared.open(runs) }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let bar = NSMenu()
        let appMenu = NSMenu()
        bar.addItem(withTitle: "Adv Detection", action: nil, keyEquivalent: "").submenu = appMenu
        appMenu.addItem(withTitle: "Choose local model…", action: #selector(chooseModel), keyEquivalent: "m").target = self
        appMenu.addItem(withTitle: "Show runs", action: #selector(showRuns), keyEquivalent: "r").target = self
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Quit Adv Detection", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = NSMenu(title: "Edit")
        bar.addItem(withTitle: "Edit", action: nil, keyEquivalent: "").submenu = edit
        for (label, action, key) in [("Undo","undo:","z"),("Cut","cut:","x"),("Copy","copy:","c"),
                                      ("Paste","paste:","v"),("Select All","selectAll:","a")] {
            edit.addItem(withTitle: label, action: Selector(action), keyEquivalent: key)
        }
        NSApp.mainMenu = bar
        web.navigationDelegate = self
        web.uiDelegate = self
        window.contentView = web
        window.title = "Adv Detection / starting local service"
        window.isReleasedWhenClosed = false
        window.center()
        if !testing {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
            if model == nil { chooseModel() }
        }
        service.executableURL = Bundle.main.resourceURL!.appendingPathComponent("forge-service/forge-service")
        if testing {
            service.arguments = ["--runs", FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString).path]
            DispatchQueue.main.asyncAfter(deadline: .now() + 25) {
                if !self.quitting { NSApp.terminate(nil) }
            }
        } else {
            service.arguments = ["--runs", runs.path] + (model.map { ["--model",$0] } ?? [])
        }
        let output = Pipe()
        service.standardOutput = output
        service.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                guard let self else { return }
                if self.quitting { NSApp.terminate(nil) }
                else {
                    if !self.testing { self.alert("The local service stopped. Reopen the app to try again.") }
                    NSApp.terminate(nil)
                }
            }
        }
        do { try service.run() } catch {
            alert("Could not start the bundled service.")
            NSApp.terminate(nil)
            return
        }
        DispatchQueue.global().async {
            let line = String(decoding: output.fileHandleForReading.availableData, as: UTF8.self)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            DispatchQueue.main.async {
                guard let url = URL(string: line), url.host == "127.0.0.1",
                      url.scheme == "http", url.port != nil else { return }
                self.origin = url
                self.web.load(URLRequest(url: url))
                self.window.title = "Adv Detection"
            }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard service.isRunning else { return .terminateNow }
        quitting = true
        window.title = "Adv Detection / finishing active work"
        service.terminate()
        return .terminateCancel
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard testing else { return }
        Task {
            let check = """
                for (let i=0; i<50 && !document.querySelector('#advisory'); i++) {
                    await new Promise(resolve => setTimeout(resolve, 100))
                }
                const response = await fetch('/api/status')
                const state = await response.json()
                return response.ok && !state.active && !!document.querySelector('#advisory')
            """
            do {
                let ok = try await webView.callAsyncJavaScript(check, arguments: [:], in: nil, contentWorld: .page) as? Bool
                let status = ok == true ? "native window check passed" : "native window check failed"
                FileHandle.standardOutput.write(Data((status + "\n").utf8))
            } catch {
                print("Window check failed", error)
            }
            NSApp.terminate(nil)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url, let base = origin else { decisionHandler(.cancel); return }
        let local = url.scheme == base.scheme && url.host == base.host && url.port == base.port
        let blob = url.absoluteString.hasPrefix("blob:" + base.absoluteString)
        if action.shouldPerformDownload && (blob || local) { decisionHandler(.download) }
        else { decisionHandler(local ? .allow : .cancel) }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { result in completionHandler(result == .OK ? panel.urls : nil) }
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping @MainActor @Sendable (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
        panel.beginSheetModal(for: window) { result in completionHandler(result == .OK ? panel.url : nil) }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        if (error as NSError).code != NSURLErrorCancelled { alert("Download failed. Try a new file name.") }
    }
}

let app = NSApplication.shared
let desktop = Desktop()
app.setActivationPolicy(.regular)
app.delegate = desktop
app.run()
