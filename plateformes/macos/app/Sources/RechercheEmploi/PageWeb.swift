// Le tableau de bord dans une vue web : liens externes dans le navigateur, fichiers du dossier
// (Word, PDF) enregistrés dans Téléchargements, confirmations du tableau de bord en boîtes de dialogue,
// dictée des entretiens par le micro et la reconnaissance vocale de l'ordinateur.

import AppKit
import SwiftUI
import WebKit

struct PageWeb: NSViewRepresentable {
    let url: URL
    @ObservedObject var etat: Etat

    func makeCoordinator() -> Coordinateur { Coordinateur(base: url, etat: etat) }

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.applicationNameForUserAgent = "RechercheEmploi"
        // Dictée des entretiens, sur l'ordinateur (Dictee.swift).
        config.userContentController.add(context.coordinator.dictee, name: "dictee")
        let vue = WKWebView(frame: .zero, configuration: config)
        context.coordinator.dictee.vue = vue
        vue.navigationDelegate = context.coordinator
        vue.uiDelegate = context.coordinator
        vue.allowsBackForwardNavigationGestures = true
        // Le tableau de bord exige son jeton : posé en cookie avant le premier chargement. `ouverture=1` :
        // la fenêtre s'ouvre, ce qui reste à trancher passe d'abord (le tri), même si la vue a gardé son cookie.
        // Une page demandée (clic sur une notification, « Navigateur ») passe avant : elle est chargée d'emblée.
        var adresse = URLComponents(url: url, resolvingAgainstBaseURL: false)
        adresse?.queryItems = [URLQueryItem(name: "ouverture", value: "1")]
        let ouverture = adresse?.url ?? url
        let coordinateur = context.coordinator
        let etat = etat, base = url
        let charger: @MainActor () -> Void = {
            coordinateur.charge = true
            if let page = etat.pageDemandee {
                etat.pageDemandee = nil
                vue.load(URLRequest(url: PageWeb.adresse(page, base: base)))
            } else {
                vue.load(URLRequest(url: ouverture))
            }
        }
        if let jeton = etat.jeton, let hote = url.host {
            PageWeb.poserJeton(jeton, hote: hote, dans: config.websiteDataStore.httpCookieStore, ensuite: charger)
        } else {
            DispatchQueue.main.async { MainActor.assumeIsolated(charger) }   // hors de la création de la vue
        }
        return vue
    }

    /// Le cookie `jobsearch_jeton` pour le seul hôte du tableau de bord (localhost), chemin /, puis
    /// `ensuite`. Jamais pour 127.0.0.1 : un cookie ignore le port, et l'écran de la machine virtuelle
    /// est servi sur 127.0.0.1 ; il ne doit pas recevoir le jeton.
    static func poserJeton(_ jeton: String, hote: String, dans magasin: WKHTTPCookieStore,
                           ensuite: @escaping @MainActor () -> Void) {
        let proprietes: [HTTPCookiePropertyKey: Any] = [
            .name: "jobsearch_jeton", .value: jeton, .domain: hote, .path: "/",
            .sameSitePolicy: HTTPCookieStringPolicy.sameSiteStrict, HTTPCookiePropertyKey("HttpOnly"): "TRUE",
        ]
        guard let cookie = HTTPCookie(properties: proprietes) else { return ensuite() }
        magasin.setCookie(cookie) { ensuite() }
    }

    /// L'adresse d'une page du tableau de bord (« navigateur », « /dossier/x#retouches ») ; ce qui sortirait
    /// du tableau de bord (autre hôte, autre port, autre schéma) mène à l'accueil.
    static func adresse(_ page: String, base: URL) -> URL {
        guard let u = URL(string: page, relativeTo: base)?.absoluteURL,
              u.scheme == base.scheme, u.host == base.host, u.port == base.port else { return base }
        return u
    }

    func updateNSView(_ vue: WKWebView, context: Context) {
        // Hors de la mise à jour de la vue : changer un @Published ici est interdit.
        if etat.connexionDemandee, !vue.isLoading { DispatchQueue.main.async { context.coordinator.ouvrirConnexion(vue) } }
        // Avant le premier chargement, la page demandée attend : `charger` (makeNSView) la prend.
        if etat.pageDemandee != nil, context.coordinator.charge {
            DispatchQueue.main.async {
                guard let page = etat.pageDemandee else { return }
                etat.pageDemandee = nil
                vue.load(URLRequest(url: PageWeb.adresse(page, base: url)))
            }
        }
        if etat.rechargerAccueil {
            DispatchQueue.main.async {
                etat.rechargerAccueil = false
                if vue.url?.path == "/" { vue.reload() }   // seulement si la personne est encore sur l'accueil
            }
        }
    }

    final class Coordinateur: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
        let base: URL
        let etat: Etat
        let dictee = Dictee()
        /// Le premier chargement est parti (jeton posé) : une page demandée peut alors être chargée.
        var charge = false
        init(base: URL, etat: Etat) { self.base = base; self.etat = etat }

        /// La modale de connexion à l'IA du tableau de bord (_connexion_ia.html).
        @MainActor func ouvrirConnexion(_ vue: WKWebView) {
            etat.connexionDemandee = false
            let id = (try? JSONSerialization.data(withJSONObject: [etat.iaId]))
                .flatMap { String(data: $0, encoding: .utf8) }.map { String($0.dropFirst().dropLast()) } ?? "\"claude\""
            let nom = (try? JSONSerialization.data(withJSONObject: [etat.iaNom]))
                .flatMap { String(data: $0, encoding: .utf8) }.map { String($0.dropFirst().dropLast()) } ?? "\"Claude\""
            vue.evaluateJavaScript("window.ouvrirConnexionIA && window.ouvrirConnexionIA(\(id), \(nom))")
        }

        func webView(_ vue: WKWebView, didFinish navigation: WKNavigation!) {
            MainActor.assumeIsolated { if etat.connexionDemandee { ouvrirConnexion(vue) } }
        }

        /// Le tableau de bord lui-même : l'hôte et le port de l'adresse de base, en http(s). Aucune
        /// autre adresse locale (127.0.0.1, autre port : un service de la machine virtuelle) ne se
        /// charge dans la page principale.
        private func interne(_ url: URL?) -> Bool {
            guard let url else { return true }
            return ["http", "https"].contains(url.scheme?.lowercased() ?? "")
                && url.host?.lowercased() == base.host?.lowercased() && url.port == base.port
        }

        /// L'hôte du cookie sur un autre port : le cookie suivrait (il ignore le port).
        private func hoteDuJetonAilleurs(_ url: URL) -> Bool {
            url.host?.lowercased() == base.host?.lowercased() && url.port != base.port
        }

        /// Ce qui part vers le navigateur ou la messagerie de l'utilisateur ; tout autre schéma est refusé.
        private func externe(_ url: URL) -> Bool { ["http", "https", "mailto"].contains(url.scheme?.lowercased() ?? "") }

        /// Une adresse externe, dans l'application que macOS lui associe (le navigateur, en principe). Ce que macOS
        /// en a fait va dans logs/liens.log : l'hôte seul (jamais le chemin ni les paramètres, où passent les
        /// jetons d'une connexion), l'application qui l'a reçue ou l'erreur. Un lien qui « ne fait rien » (une
        /// application web installée qui prend l'adresse, une fenêtre ouverte derrière) se comprend ainsi.
        private func ouvrirDehors(_ url: URL) {
            let hote = url.scheme?.lowercased() == "mailto" ? "mailto" : (url.host ?? "?")
            let journal = etat.donnees + "/logs/liens.log"
            NSWorkspace.shared.open(url, configuration: NSWorkspace.OpenConfiguration()) { app, erreur in
                let issue: String
                if let erreur { issue = "échec : \(erreur.localizedDescription)" }
                else { issue = "ouvert dans \(app?.bundleURL?.lastPathComponent ?? app?.bundleIdentifier ?? "?")" }
                Coordinateur.noter("\(hote) · \(issue)", dans: journal)
            }
        }

        private static func noter(_ texte: String, dans chemin: String) {
            let date = ISO8601DateFormatter.string(from: Date(), timeZone: .current, formatOptions: [.withInternetDateTime])
            guard let ligne = "\(date) · \(texte)\n".data(using: .utf8) else { return }
            try? FileManager.default.createDirectory(atPath: (chemin as NSString).deletingLastPathComponent,
                                                     withIntermediateDirectories: true)
            if !FileManager.default.fileExists(atPath: chemin) {
                FileManager.default.createFile(atPath: chemin, contents: nil, attributes: [.posixPermissions: 0o600])
            }
            guard let h = FileHandle(forWritingAtPath: chemin) else { return }
            defer { try? h.close() }
            _ = try? h.seekToEnd()
            try? h.write(contentsOf: ligne)
        }

        // Liens vers les annonces, les employeurs… : dans le navigateur de l'utilisateur.
        func webView(_ vue: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
            guard let url = action.request.url else { return decisionHandler(.cancel) }
            let schema = url.scheme?.lowercased() ?? ""
            // Un cadre de la page (l'écran de la machine virtuelle, servi sur 127.0.0.1, sans le cookie)
            // reste dans la page ; jamais l'hôte du cookie sur un autre port.
            let cadre = action.targetFrame.map { !$0.isMainFrame } ?? false
            if cadre {
                let permis = ["http", "https", "about", "data", "blob"].contains(schema) && !hoteDuJetonAilleurs(url)
                return decisionHandler(permis ? .allow : .cancel)
            }
            if interne(url) || url.absoluteString == "about:blank" { return decisionHandler(.allow) }
            if externe(url) { ouvrirDehors(url) }
            // file:, javascript:, schémas d'autres applications… : ni dans la vue, ni ailleurs.
            decisionHandler(.cancel)
        }

        // target="_blank" : même règle.
        func webView(_ vue: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            if let url = action.request.url {
                if interne(url) { vue.load(URLRequest(url: url)) } else if externe(url) { ouvrirDehors(url) }
            }
            return nil
        }

        // Ce que la vue ne sait pas afficher (Word…) : téléchargé.
        func webView(_ vue: WKWebView, decidePolicyFor reponse: WKNavigationResponse,
                     decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void) {
            let piece = (reponse.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? ""
            decisionHandler(reponse.canShowMIMEType && !piece.lowercased().hasPrefix("attachment") ? .allow : .download)
        }

        func webView(_ vue: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
            download.delegate = self
        }

        func webView(_ vue: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
            download.delegate = self
        }

        func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                      completionHandler: @escaping @MainActor (URL?) -> Void) {
            let dossier = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
            var cible = dossier.appendingPathComponent(suggestedFilename)
            var n = 1
            while FileManager.default.fileExists(atPath: cible.path) {
                let nom = (suggestedFilename as NSString).deletingPathExtension
                let ext = (suggestedFilename as NSString).pathExtension
                cible = dossier.appendingPathComponent("\(nom) \(n)" + (ext.isEmpty ? "" : ".\(ext)"))
                n += 1
            }
            completionHandler(cible)
        }

        func downloadDidFinish(_ download: WKDownload) {
            if let url = download.progress.fileURL { NSWorkspace.shared.activateFileViewerSelecting([url]) }
        }

        // <input type="file"> (import du CV, page Ton parcours) : sans ce panneau, la vue web ne fait rien au clic.
        func webView(_ vue: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor ([URL]?) -> Void) {
            let panneau = NSOpenPanel()
            panneau.canChooseFiles = true
            panneau.canChooseDirectories = parameters.allowsDirectories
            panneau.allowsMultipleSelection = parameters.allowsMultipleSelection
            panneau.prompt = "Choisir"
            guard let fenetre = vue.window else {
                completionHandler(panneau.runModal() == .OK ? panneau.urls : nil)
                return
            }
            panneau.beginSheetModal(for: fenetre) { reponse in
                MainActor.assumeIsolated { completionHandler(reponse == .OK ? panneau.urls : nil) }
            }
        }

        // confirm() et alert() du tableau de bord (« Retirer cette source ? »…).
        func webView(_ vue: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (Bool) -> Void) {
            let a = NSAlert()
            a.messageText = message
            a.addButton(withTitle: "Confirmer")
            a.addButton(withTitle: "Annuler")
            completionHandler(a.runModal() == .alertFirstButtonReturn)
        }

        func webView(_ vue: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor () -> Void) {
            let a = NSAlert()
            a.messageText = message
            a.runModal()
            completionHandler()
        }
    }
}
