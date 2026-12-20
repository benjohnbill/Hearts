import AppKit

MainActor.assumeIsolated {
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    let panel = ObservationPanel { TextEdit.select() }
    let workspace = NSWorkspace.shared.notificationCenter
    for event in [NSWorkspace.sessionDidResignActiveNotification, NSWorkspace.screensDidSleepNotification,
                  NSWorkspace.willSleepNotification, NSWorkspace.didActivateApplicationNotification] {
        workspace.addObserver(panel, selector: #selector(ObservationPanel.stop), name: event, object: nil)
    }
    DistributedNotificationCenter.default().addObserver(panel, selector: #selector(ObservationPanel.stop),
        name: Notification.Name("com.apple.screenIsLocked"), object: nil)
    NotificationCenter.default.addObserver(forName: NSWindow.willCloseNotification, object: panel, queue: .main) { _ in
        NSApplication.shared.terminate(nil)
    }
    panel.orderFrontRegardless()
    app.run()
}
