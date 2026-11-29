import SwiftUI

struct ContentView: View {
    @EnvironmentObject var m: Model
    @Environment(\.colorScheme) private var scheme
    @State private var showSettings = false
    @State private var showScanner = false
    @State private var confirm: String? = nil
    @State private var askTimer = false
    @State private var timerText = ""

    private var c: Palette { scheme == .dark ? .dark : .light }
    private var ready: Bool { m.online == true && m.busy == nil }

    var body: some View {
        ZStack(alignment: .bottom) {
            c.bg.ignoresSafeArea()
            ScrollView {
                VStack(spacing: 18) {
                    header
                    powerButton
                    statusBlock
                    if m.linked { quickActions }
                    if (ready && m.actions.contains("timer")) || (m.timerAction != nil && m.online == true) { timerCard }
                    if ready && m.actions.contains("media") { mediaCard }
                    Spacer(minLength: 40)
                }
                .padding(20)
            }
            if let t = m.toast {
                Text(t)
                    .font(.subheadline).multilineTextAlignment(.center)
                    .foregroundColor(.white).padding(.horizontal, 16).padding(.vertical, 12)
                    .background(m.toastIsError ? Color(hex: "E5567F") : c.accent)
                    .clipShape(RoundedRectangle(cornerRadius: 14))
                    .padding(.horizontal, 20).padding(.bottom, 16)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.easeInOut(duration: 0.25), value: m.toast)
        .sheet(isPresented: $showSettings) { SettingsView().environmentObject(m) }
        .fullScreenCover(isPresented: $showScanner) { scannerScreen }
        .alert(confirm == "shutdown" ? T("Pc afsluiten?", "Shut down PC?") : T("Pc herstarten?", "Restart PC?"),
               isPresented: Binding(get: { confirm != nil }, set: { if !$0 { confirm = nil } })) {
            Button(T("Ja", "Yes"), role: .destructive) { if let x = confirm { m.send(x) }; confirm = nil }
            Button(T("Annuleren", "Cancel"), role: .cancel) { confirm = nil }
        } message: {
            Text(confirm == "shutdown"
                 ? T("\(m.displayName) wordt over een paar seconden afgesloten.", "\(m.displayName) will shut down in a few seconds.")
                 : T("\(m.displayName) wordt over een paar seconden herstart.", "\(m.displayName) will restart in a few seconds."))
        }
        .alert(T("\(m.actionName(m.timerChoice)) over hoeveel minuten?", "\(m.actionName(m.timerChoice)) in how many minutes?"),
               isPresented: $askTimer) {
            TextField(T("Minuten (1–1440)", "Minutes (1–1440)"), text: $timerText).keyboardType(.numberPad)
            Button(T("Start", "Start")) {
                if let n = Int(timerText), (1...1440).contains(n) { startTimer(n) }
                else { m.showToast(T("Kies 1 tot 1440 minuten.", "Choose 1 to 1440 minutes."), error: true) }
            }
            Button(T("Annuleren", "Cancel"), role: .cancel) {}
        }
    }

    // ---- onderdelen ---------------------------------------------------------------------- //
    private var header: some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text("Easy Power").font(.title2.bold()).foregroundColor(c.text)
                Text(T("Je pc, bediend vanaf je telefoon", "Your PC, controlled from your phone"))
                    .font(.footnote).foregroundColor(c.muted)
            }
            Spacer()
            Button { showSettings = true } label: {
                Image(systemName: "gearshape.fill").font(.title3).foregroundColor(c.text)
                    .frame(width: 44, height: 44).background(c.card).clipShape(Circle())
            }
            .accessibilityLabel(T("Instellingen", "Settings"))
        }
    }

    private var orbColor: Color {
        if !m.linked { return c.accent }
        if m.busy != nil { return c.amber }
        return m.online == true ? c.green : c.gray
    }

    private var powerButton: some View {
        Button(action: powerTapped) {
            ZStack {
                Circle().fill(orbColor.opacity(0.22)).frame(width: 250, height: 250)
                Circle().fill(orbColor).frame(width: 190, height: 190)
                    .shadow(color: orbColor.opacity(0.45), radius: 24, y: 8)
                if m.busy != nil {
                    ProgressView().progressViewStyle(.circular).tint(.white).scaleEffect(2)
                } else {
                    Image(systemName: m.linked ? "power" : "qrcode.viewfinder")
                        .font(.system(size: 76, weight: .semibold))
                        .foregroundColor(m.linked && m.online != true ? c.text.opacity(0.7) : .white)
                }
            }
        }
        .buttonStyle(.plain)
        .padding(.top, 8)
    }

    private var statusBlock: some View {
        VStack(spacing: 6) {
            Text(statusText).font(.title3.bold()).foregroundColor(statusColor).multilineTextAlignment(.center)
            Text(tapText).font(.footnote).foregroundColor(c.muted).multilineTextAlignment(.center)
        }
    }

    private var statusText: String {
        if !m.linked { return T("Nog geen pc gekoppeld", "No PC linked yet") }
        switch m.busy {
        case .wake: return T("Aanzetten…", "Turning on…")
        case .shutdown: return T("Afsluiten…", "Shutting down…")
        case .restart: return T("Herstarten…", "Restarting…")
        case .sleep: return T("Naar slaapstand…", "Going to sleep…")
        case nil: break
        }
        if m.online == true { return T("\(m.displayName) staat aan", "\(m.displayName) is on") }
        return T("Pc is uit of niet bereikbaar", "PC is off or not reachable")
    }

    private var statusColor: Color {
        if m.busy != nil { return c.amber }
        return m.linked && m.online == true ? c.green : c.text
    }

    private var tapText: String {
        if !m.linked { return T("Tik om de QR-code op je pc te scannen", "Tap to scan the QR code on your PC") }
        switch m.busy {
        case .wake: return T("Wachten op de pc (maximaal 2 minuten). Tik om opnieuw te sturen.", "Waiting for the PC (up to 2 minutes). Tap to send again.")
        case nil: break
        default: return T("Een moment geduld", "One moment")
        }
        if m.online == true { return m.pausedOnPc ? T("Afstandsbediening staat gepauzeerd op de pc", "Remote control is paused on the PC") : T("Tik om af te sluiten", "Tap to shut down") }
        return T("Tik om hem aan te zetten", "Tap to turn it on")
    }

    private func powerTapped() {
        if !m.linked { showScanner = true; return }
        if m.busy == .wake { m.wake(); return }
        if m.busy != nil { return }
        if m.online == true { confirm = "shutdown" } else { m.wake() }
    }

    private var quickActions: some View {
        HStack(spacing: 10) {
            quick("arrow.clockwise", T("Herstarten", "Restart"), "restart") { confirm = "restart" }
            quick("moon.fill", T("Slaapstand", "Sleep"), "sleep") { m.send("sleep") }
            quick("lock.fill", T("Vergrendelen", "Lock"), "lock") { m.send("lock") }
        }
    }

    private func quick(_ icon: String, _ label: String, _ cmd: String, _ action: @escaping () -> Void) -> some View {
        let on = ready && m.actions.contains(cmd)
        return Button(action: action) {
            VStack(spacing: 6) {
                Image(systemName: icon).font(.title3)
                Text(label).font(.caption.weight(.semibold))
            }
            .frame(maxWidth: .infinity).padding(.vertical, 14)
            .foregroundColor(c.text).background(c.card).clipShape(RoundedRectangle(cornerRadius: 16))
        }
        .disabled(!on).opacity(on ? 1 : 0.4)
    }

    private func card<Content: View>(_ title: String, @ViewBuilder _ content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(title).font(.headline).foregroundColor(c.text)
            content()
        }
        .frame(maxWidth: .infinity, alignment: .leading).padding(16)
        .background(c.card).clipShape(RoundedRectangle(cornerRadius: 20))
    }

    private func pill(_ label: String, _ cmd: String) -> some View {
        let sel = m.timerChoice == cmd
        return Button { m.timerChoice = cmd } label: {
            Text(label).font(.subheadline.weight(.semibold))
                .padding(.horizontal, 16).padding(.vertical, 8)
                .foregroundColor(sel ? .white : c.text).background(sel ? c.accent : c.card2).clipShape(Capsule())
        }
    }

    private var timerCard: some View {
        card(T("Slaaptimer", "Sleep timer")) {
            if let end = m.timerEndsAt, let a = m.timerAction {
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    let left = max(0, Int(end.timeIntervalSince(ctx.date)))
                    Text(T("\(m.actionName(a)) over \(fmt(left))", "\(m.actionName(a)) in \(fmt(left))"))
                        .font(.title3.bold()).foregroundColor(c.accent)
                }
                bigButton(T("Timer annuleren", "Cancel timer")) { m.send("timer_cancel") }
            } else {
                HStack(spacing: 8) {
                    if m.actions.contains("shutdown") { pill(T("Afsluiten", "Shut down"), "shutdown") }
                    if m.actions.contains("sleep") { pill(T("Slaapstand", "Sleep"), "sleep") }
                }
                HStack(spacing: 8) {
                    ForEach([15, 30, 45, 60], id: \.self) { mins in
                        bigButton("\(mins) min") { startTimer(mins) }
                    }
                }
                bigButton(T("Andere tijd…", "Other time…")) { timerText = ""; askTimer = true }
            }
        }
    }

    private func bigButton(_ label: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(label).font(.subheadline.weight(.semibold)).foregroundColor(c.text)
                .frame(maxWidth: .infinity).padding(.vertical, 11)
                .background(c.card2).clipShape(RoundedRectangle(cornerRadius: 12))
        }
    }

    private func startTimer(_ minutes: Int) {
        let act = m.actions.contains(m.timerChoice) ? m.timerChoice : (m.actions.contains("shutdown") ? "shutdown" : "sleep")
        m.send("timer:\(act):\(minutes)")
    }

    private func fmt(_ s: Int) -> String {
        s >= 3600 ? String(format: "%d:%02d:%02d", s / 3600, (s % 3600) / 60, s % 60)
                  : String(format: "%d:%02d", s / 60, s % 60)
    }

    private var mediaCard: some View {
        card("Media") {
            HStack(spacing: 8) {
                media("backward.fill", "prev"); media("playpause.fill", "play_pause"); media("forward.fill", "next")
            }
            HStack(spacing: 8) {
                media("speaker.wave.1.fill", "vol_down"); media("speaker.slash.fill", "mute"); media("speaker.wave.3.fill", "vol_up")
            }
        }
    }

    private func media(_ icon: String, _ cmd: String) -> some View {
        Button { m.send(cmd) } label: {
            Image(systemName: icon).font(.title3).foregroundColor(c.text)
                .frame(maxWidth: .infinity).padding(.vertical, 14)
                .background(c.card2).clipShape(RoundedRectangle(cornerRadius: 14))
        }
    }

    private var scannerScreen: some View {
        ZStack(alignment: .topTrailing) {
            QRScannerView(onCode: { code in
                showScanner = false
                if !m.handleQR(code) { m.showToast(T("Dit is geen Easy Power QR-code.", "This isn't an Easy Power QR code."), error: true) }
            }, onFail: {
                showScanner = false
                m.showToast(T("Scannen mislukt. Geef toegang tot de camera of typ de gegevens zelf in bij Instellingen.",
                              "Scanning failed. Allow camera access or enter the details manually in Settings."), error: true)
            }).ignoresSafeArea()
            Button { showScanner = false } label: {
                Image(systemName: "xmark.circle.fill").font(.system(size: 34)).foregroundColor(.white).padding(20)
            }
        }
    }
}
