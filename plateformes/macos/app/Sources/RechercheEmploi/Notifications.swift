// Les notifications de Piston : de vraies notifications de macOS, à son nom et à son icône.
//
// Python ne peut pas les poster lui-même (UserNotifications n'appartient qu'à l'application) : il dépose
// chaque notification en JSON dans `<données>/notifications` (src/jobsearch/hote/macos.py, `deposer`),
// dossier que l'application lui donne par JOBSEARCH_NOTIFICATIONS (Etat.swift). L'application surveille ce
// dossier, poste ce qui arrive et efface le fichier. Un clic sur la notification, ou sur son bouton, ouvre
// la fenêtre à la page qu'elle désigne (`lien`, un chemin du tableau de bord) ; jamais Chrome, jamais une
// adresse extérieure.

import AppKit
import Foundation
import UserNotifications

/// Une notification déposée par Python. Seuls ces champs sont lus.
struct NotificationDeposee: Decodable {
    let titre: String
    let texte: String
    let urgent: Bool?
    let lien: String?
    let bouton: String?
}

final class Notifications: NSObject, UNUserNotificationCenterDelegate, @unchecked Sendable {
    static let partage = Notifications()

    /// L'identifiant de l'action « bouton » d'une notification ; le clic sur la notification elle-même
    /// arrive sous `UNNotificationDefaultActionIdentifier`. Les deux ouvrent la page.
    static let actionOuvrir = "ouvrir"
    /// Une notification restée dans le dossier plus longtemps (application fermée entre-temps) n'est plus postée.
    static let ageMaximum: TimeInterval = 6 * 3600

    /// Ce que fait un clic : ouvrir la fenêtre à cette page (posé par l'application, Etat.montrer).
    var ouvrir: (@MainActor (String) -> Void)?

    private let file = DispatchQueue(label: "piston.notifications")
    private var dossier: URL?
    private var source: DispatchSourceFileSystemObject?
    private var minuterie: DispatchSourceTimer?
    /// Les catégories déjà connues de macOS, une par texte de bouton.
    private var categories: [String: UNNotificationCategory] = [:]

    /// À appeler avant la fin du lancement : un clic sur une notification qui lance l'application
    /// arrive à ce délégué.
    func installer() {
        UNUserNotificationCenter.current().delegate = self
    }

    /// Demande l'autorisation (une fois, la première fois), puis surveille le dossier.
    func demarrer(dossier: String) {
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
        file.async { [self] in
            let url = URL(fileURLWithPath: dossier, isDirectory: true)
            try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true,
                                                     attributes: [.posixPermissions: 0o700])
            self.dossier = url
            surveiller(url)
            relever()
        }
    }

    /// Le dossier change (fichier renommé en .json) : on relève. Une minuterie lente rattrape ce que la
    /// surveillance aurait manqué.
    private func surveiller(_ url: URL) {
        let fd = open(url.path, O_EVTONLY)
        if fd >= 0 {
            let s = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: [.write, .rename],
                                                              queue: file)
            s.setEventHandler { [weak self] in self?.relever() }
            s.setCancelHandler { close(fd) }
            s.resume()
            source = s
        }
        let t = DispatchSource.makeTimerSource(queue: file)
        t.schedule(deadline: .now() + 15, repeating: 15)
        t.setEventHandler { [weak self] in self?.relever() }
        t.resume()
        minuterie = t
    }

    /// Poste chaque notification déposée, dans l'ordre, puis efface son fichier.
    private func relever() {
        guard let dossier else { return }
        let fm = FileManager.default
        guard let noms = try? fm.contentsOfDirectory(atPath: dossier.path) else { return }
        for nom in noms.sorted() {
            let chemin = dossier.appendingPathComponent(nom)
            if nom.hasSuffix(".tmp") {
                // Un dépôt abandonné en cours d'écriture : effacé au bout d'une heure.
                if let d = (try? fm.attributesOfItem(atPath: chemin.path))?[.modificationDate] as? Date,
                   -d.timeIntervalSinceNow > 3600 { try? fm.removeItem(at: chemin) }
                continue
            }
            guard nom.hasSuffix(".json") else { continue }
            let date = (try? fm.attributesOfItem(atPath: chemin.path))?[.modificationDate] as? Date
            let donnees = try? Data(contentsOf: chemin, options: [.uncached])
            try? fm.removeItem(at: chemin)
            guard let donnees, donnees.count <= 64_000,
                  let n = try? JSONDecoder().decode(NotificationDeposee.self, from: donnees) else { continue }
            if let date, -date.timeIntervalSinceNow > Notifications.ageMaximum { continue }
            poster(n)
        }
    }

    private func poster(_ n: NotificationDeposee) {
        let contenu = UNMutableNotificationContent()
        contenu.title = String(n.titre.prefix(200))
        contenu.body = String(n.texte.prefix(900))
        if n.urgent == true { contenu.sound = .default }
        contenu.userInfo = ["lien": Notifications.lienLocal(n.lien)]
        let centre = UNUserNotificationCenter.current()
        let envoyer = {
            centre.add(UNNotificationRequest(identifier: UUID().uuidString, content: contenu, trigger: nil))
        }
        guard let bouton = n.bouton?.trimmingCharacters(in: .whitespacesAndNewlines), !bouton.isEmpty else {
            return envoyer()
        }
        // Une catégorie par texte de bouton : macOS doit la connaître avant que la notification arrive.
        let id = "bouton." + String(bouton.prefix(40))
        contenu.categoryIdentifier = id
        if categories[id] != nil { return envoyer() }
        categories[id] = UNNotificationCategory(
            identifier: id,
            actions: [UNNotificationAction(identifier: Notifications.actionOuvrir, title: String(bouton.prefix(40)),
                                           options: [.foreground])],
            intentIdentifiers: [], options: [])
        centre.setNotificationCategories(Set(categories.values))
        // La catégorie s'enregistre de façon asynchrone : on la relit avant de poster.
        centre.getNotificationCategories { _ in envoyer() }
    }

    /// Un chemin du tableau de bord (« /dossier/x#retouches ») ; tout le reste mène à l'accueil.
    static func lienLocal(_ lien: String?) -> String {
        guard let lien, lien.hasPrefix("/"), !lien.hasPrefix("//"), !lien.contains("\\"),
              lien.unicodeScalars.allSatisfy({ $0.value >= 32 }) else { return "/" }
        return String(lien.prefix(500))
    }

    // MARK: - UNUserNotificationCenterDelegate

    /// Application au premier plan : la notification s'affiche quand même (bannière, centre de notifications).
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound])
    }

    /// Un clic sur la notification ou sur son bouton : la fenêtre s'ouvre à la page désignée.
    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        let action = response.actionIdentifier
        let lien = Notifications.lienLocal(response.notification.request.content.userInfo["lien"] as? String)
        if action == UNNotificationDefaultActionIdentifier || action == Notifications.actionOuvrir {
            DispatchQueue.main.async {
                MainActor.assumeIsolated { self.ouvrir?(lien) }
            }
        }
        completionHandler()
    }
}
