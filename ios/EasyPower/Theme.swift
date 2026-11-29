import SwiftUI

extension Color {
    init(hex: String) {
        let s = hex.trimmingCharacters(in: CharacterSet(charactersIn: "#"))
        let v = UInt64(s, radix: 16) ?? 0
        self.init(red: Double((v >> 16) & 0xFF) / 255, green: Double((v >> 8) & 0xFF) / 255, blue: Double(v & 0xFF) / 255)
    }
}

/// Zelfde kleuren als de Android-app (thema "Aurora", licht en donker).
struct Palette {
    let bg, card, card2, text, muted, accent, green, amber, gray: Color

    static let light = Palette(bg: Color(hex: "EEEAFB"), card: Color(hex: "FBFAFF"), card2: Color(hex: "E5E0F6"),
                               text: Color(hex: "2E2F6B"), muted: Color(hex: "726F9A"), accent: Color(hex: "8E7CF0"),
                               green: Color(hex: "27B79A"), amber: Color(hex: "EE9F45"), gray: Color(hex: "C6C1E2"))
    static let dark = Palette(bg: Color(hex: "151230"), card: Color(hex: "1F1B42"), card2: Color(hex: "2D2858"),
                              text: Color(hex: "F2EFFF"), muted: Color(hex: "A9A4D0"), accent: Color(hex: "9D8CFF"),
                              green: Color(hex: "34D3A8"), amber: Color(hex: "F5A94F"), gray: Color(hex: "413C74"))
}
