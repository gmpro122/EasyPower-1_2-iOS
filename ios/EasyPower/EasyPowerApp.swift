import SwiftUI

@main
struct EasyPowerApp: App {
    @StateObject private var model = Model()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(model)
                .onAppear { model.startPolling() }
                .onChange(of: phase) { p in
                    if p == .active { model.startPolling() } else { model.stopPolling() }
                }
        }
    }
}
