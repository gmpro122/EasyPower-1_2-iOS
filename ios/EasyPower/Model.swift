import SwiftUI

enum Busy: String { case wake, shutdown, restart, sleep }

@MainActor
final class Model: ObservableObject {
    private let d = UserDefaults.standard

    // opgeslagen koppeling
    @Published var ip: String { didSet { d.set(ip, forKey: "ip") } }
    @Published var port: Int { didSet { d.set(port, forKey: "port") } }
    @Published var pin: String { didSet { d.set(pin, forKey: "pin") } }
    @Published var mac: String { didSet { d.set(mac, forKey: "mac") } }
    @Published var bc: String { didSet { d.set(bc, forKey: "bc") } }
    @Published var pcName: String { didSet { d.set(pcName, forKey: "pcname") } }
    @Published var timerChoice: String { didSet { d.set(timerChoice, forKey: "timer_action") } }

    // live status
    @Published var online: Bool? = nil
    @Published var pausedOnPc = false
    @Published var actions: Set<String> = []
    @Published var timerAction: String? = nil
    @Published var timerEndsAt: Date? = nil
    @Published var busy: Busy? = nil
    @Published var toast: String? = nil
    @Published var toastIsError = false

    private var busyUntil = Date.distantPast
    private var sawOffline = false
    private var pollTask: Task<Void, Never>?

    init() {
        ip = d.string(forKey: "ip") ?? ""
        let p = d.integer(forKey: "port")
        port = p == 0 ? Net.port : p
        pin = d.string(forKey: "pin") ?? ""
        mac = d.string(forKey: "mac") ?? ""
        bc = d.string(forKey: "bc") ?? ""
        pcName = d.string(forKey: "pcname") ?? ""
        timerChoice = d.string(forKey: "timer_action") ?? "shutdown"
    }

    var linked: Bool { !ip.isEmpty }
    var displayName: String { pcName.isEmpty ? "PC" : pcName }

    // ---- koppelen ------------------------------------------------------------------------ //
    /// QR-inhoud: easypower://connect?ip=..&port=5050&pin=123456&mac=AA%3ABB..&bc=..&name=MIJN-PC
    func handleQR(_ raw: String) -> Bool {
        guard let c = URLComponents(string: raw), c.scheme == "easypower" else { return false }
        func q(_ n: String) -> String { c.queryItems?.first(where: { $0.name == n })?.value ?? "" }
        guard !q("ip").isEmpty else { return false }
        ip = q("ip"); pin = q("pin"); mac = q("mac"); bc = q("bc"); pcName = q("name")
        port = Int(q("port")) ?? Net.port
        online = nil
        showToast(T("Gekoppeld!", "Linked!"), error: false)
        return true
    }

    func unlink() {
        ip = ""; pin = ""; mac = ""; bc = ""; pcName = ""; port = Net.port
        online = nil; busy = nil; actions = []; timerAction = nil; timerEndsAt = nil
    }

    // ---- status volgen ------------------------------------------------------------------- //
    func startPolling() {
        pollTask?.cancel()
        pollTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.pollOnce()
                try? await Task.sleep(nanoseconds: 2_500_000_000)
            }
        }
    }

    func stopPolling() { pollTask?.cancel(); pollTask = nil }

    private func pollOnce() async {
        let ip = self.ip, port = self.port
        let h: Hello? = ip.isEmpty ? nil : await Net.hello(ip: ip, port: port, timeout: 1.5)
        if Task.isCancelled { return }
        apply(h)
    }

    private func apply(_ h: Hello?) {
        online = (h != nil)
        if let h = h {
            pausedOnPc = !h.enabled
            actions = h.actions
            timerAction = h.timerAction
            timerEndsAt = h.timerAction != nil ? Date().addingTimeInterval(TimeInterval(h.timerLeft)) : nil
            if !h.name.isEmpty && h.name != pcName { pcName = h.name }
            if Net.parseMac(h.mac) != nil && h.mac != mac { mac = h.mac }
        }
        if let b = busy {
            switch b {
            case .wake: if online == true { busy = nil }
            case .shutdown, .sleep: if online == false { busy = nil }
            case .restart:
                if online == false { sawOffline = true } else if sawOffline { busy = nil }
            }
            if busy != nil && Date() > busyUntil {
                if b == .wake { showToast(T("De pc reageert niet. Controleer de Wake-on-LAN-instellingen (zie de pc-app).",
                                            "The PC isn't responding. Check the Wake-on-LAN settings (see the PC app)."), error: true) }
                busy = nil
            }
        }
    }

    // ---- acties -------------------------------------------------------------------------- //
    func wake() {
        guard Net.parseMac(mac) != nil else {
            showToast(T("MAC-adres onbekend. Scan de QR-code opnieuw of typ het MAC-adres.",
                        "MAC address unknown. Scan the QR code again or type the MAC address."), error: true)
            return
        }
        let mac = self.mac, bc = self.bc
        Task.detached { _ = await Net.wake(mac: mac, qrBroadcast: bc) }
        busy = .wake
        busyUntil = Date().addingTimeInterval(150)
        showToast(T("Wekker-signaal verstuurd…", "Wake signal sent…"), error: false)
    }

    func send(_ cmd: String) {
        guard linked else {
            showToast(T("Scan eerst de QR-code op je pc.", "Scan the QR code on your PC first."), error: true)
            return
        }
        let ip = self.ip, port = self.port, pin = self.pin
        Task {
            let res = await Net.command(ip: ip, port: port, pin: pin, cmd: cmd)
            afterCommand(cmd, res)
        }
    }

    private func afterCommand(_ cmd: String, _ res: String) {
        guard res == "ok" else { showToast(Self.errorText(res), error: true); return }
        if cmd == "lock" {
            showToast(T("Vergrendeld", "Locked"), error: false)
        } else if cmd == "timer_cancel" {
            timerAction = nil; timerEndsAt = nil
            showToast(T("Timer geannuleerd", "Timer cancelled"), error: false)
        } else if cmd.hasPrefix("timer:") {
            let p = cmd.split(separator: ":").map(String.init)
            if p.count == 3, let m = Int(p[2]) {
                timerAction = p[1]; timerEndsAt = Date().addingTimeInterval(Double(m) * 60)
                showToast(T("Timer gezet: \(actionName(p[1])) over \(m) min",
                            "Timer set: \(actionName(p[1])) in \(m) min"), error: false)
            }
        } else if let b = Busy(rawValue: cmd), b != .wake {
            busy = b
            busyUntil = Date().addingTimeInterval(cmd == "restart" ? 180 : 90)
            sawOffline = false
        }
    }

    func actionName(_ a: String) -> String {
        a == "sleep" ? T("Slaapstand", "Sleep") : T("Afsluiten", "Shut down")
    }

    static func errorText(_ r: String) -> String {
        switch r {
        case "pin": return T("Foute pincode. Scan de QR-code opnieuw of controleer de pincode op je pc.",
                             "Wrong PIN. Scan the QR code again or check the PIN on your PC.")
        case "paused": return T("De afstandsbediening is gepauzeerd in de pc-app.", "Remote control is paused in the PC app.")
        case "disabled": return T("Deze actie staat uit in de pc-app.", "This action is turned off in the PC app.")
        case "locked": return T("Te veel foute pogingen. Wacht een minuut.", "Too many wrong attempts. Wait a minute.")
        case "offline": return T("Pc niet bereikbaar. Draait Easy Power erop?", "PC not reachable. Is Easy Power running on it?")
        case "nouser": return T("Kan nu niet: er is niemand ingelogd op de pc, of Easy Power draait niet in het systeemvak.",
                                "Not possible now: nobody is logged in on the PC, or Easy Power isn't running in the tray.")
        case "unknown": return T("Werk Easy Power op de pc bij naar de nieuwste versie om dit te gebruiken.",
                                 "Update Easy Power on the PC to the latest version to use this.")
        default: return T("Er ging iets mis.", "Something went wrong.")
        }
    }

    func showToast(_ text: String, error: Bool) {
        toast = text; toastIsError = error
        let t = text
        Task {
            try? await Task.sleep(nanoseconds: 3_500_000_000)
            if toast == t { toast = nil }
        }
    }
}
