import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var m: Model
    @Environment(\.dismiss) private var dismiss
    @State private var showScanner = false
    @State private var portText = ""

    var body: some View {
        NavigationView {
            Form {
                Section {
                    Button { showScanner = true } label: {
                        Label(T("QR-code scannen", "Scan QR code"), systemImage: "qrcode.viewfinder")
                    }
                } footer: {
                    Text(T("Open Easy Power op je pc en scan de QR-code op het tabblad Start.",
                           "Open Easy Power on your PC and scan the QR code on the Start tab."))
                }
                Section(T("Handmatig invullen", "Enter manually")) {
                    field(T("Adres (IP)", "Address (IP)"), $m.ip, .numbersAndPunctuation)
                    field(T("Pincode", "PIN"), $m.pin, .numberPad)
                    field("MAC", $m.mac, .asciiCapable)
                    field(T("Broadcast (optioneel)", "Broadcast (optional)"), $m.bc, .numbersAndPunctuation)
                    HStack {
                        Text(T("Poort", "Port")); Spacer()
                        TextField("5050", text: $portText).keyboardType(.numberPad).multilineTextAlignment(.trailing)
                            .onChange(of: portText) { if let p = Int($0), p > 0, p < 65536 { m.port = p } }
                    }
                }
                if m.linked {
                    Section {
                        Button(role: .destructive) { m.unlink(); dismiss() } label: {
                            Text(T("Pc ontkoppelen", "Unlink PC"))
                        }
                    }
                }
                Section(T("Tips", "Tips")) {
                    Text(T("Telefoon en pc moeten op hetzelfde wifi-netwerk zitten. Aanzetten werkt alleen als de pc met een kabel is aangesloten en Wake-on-LAN aan staat. Geef een vast IP-adres aan je pc in je router, anders moet je opnieuw koppelen als het adres verandert.",
                           "Phone and PC must be on the same Wi-Fi network. Turning on only works if the PC is connected by cable and Wake-on-LAN is enabled. Give your PC a fixed IP address in your router, otherwise you must pair again if the address changes."))
                        .font(.footnote)
                }
                Section {
                    Text("Easy Power 1.1.0 · iOS")
                        .font(.footnote).foregroundColor(.secondary)
                }
            }
            .navigationTitle(T("Instellingen", "Settings"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button(T("Klaar", "Done")) { dismiss() } } }
            .onAppear { portText = String(m.port) }
            .fullScreenCover(isPresented: $showScanner) {
                ZStack(alignment: .topTrailing) {
                    QRScannerView(onCode: { code in
                        showScanner = false
                        if m.handleQR(code) { dismiss() }
                        else { m.showToast(T("Dit is geen Easy Power QR-code.", "This isn't an Easy Power QR code."), error: true) }
                    }, onFail: {
                        showScanner = false
                    }).ignoresSafeArea()
                    Button { showScanner = false } label: {
                        Image(systemName: "xmark.circle.fill").font(.system(size: 34)).foregroundColor(.white).padding(20)
                    }
                }
            }
        }
        .navigationViewStyle(.stack)
    }

    private func field(_ label: String, _ text: Binding<String>, _ kb: UIKeyboardType) -> some View {
        HStack {
            Text(label); Spacer()
            TextField("", text: text).keyboardType(kb).multilineTextAlignment(.trailing)
                .textInputAutocapitalization(.never).autocorrectionDisabled()
        }
    }
}
