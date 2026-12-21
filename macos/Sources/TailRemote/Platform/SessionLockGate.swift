import CoreGraphics
import Darwin
import Foundation

enum SessionLockGate {
    private typealias LockCall = @convention(c) () -> Int32
    private static let lockCall: LockCall? = {
        guard let library = dlopen("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login", RTLD_LAZY | RTLD_LOCAL),
              let address = dlsym(library, "SACLockScreenImmediate") else { return nil }
        return unsafeBitCast(address, to: LockCall.self)
    }()

    static func state() -> Bool? {
        guard let session = CGSessionCopyCurrentDictionary() as? [String: Any] else { return nil }
        // The unlocked session can omit this key. Only explicit true authorizes capture.
        return (session["CGSSessionScreenIsLocked"] as? Bool) == true
    }

    static func probe() {
        print("lockAPI=\(lockCall != nil) session=\(state().map { $0 ? "locked" : "unlocked" } ?? "unknown") capturePermission=\(CGPreflightScreenCaptureAccess())")
        print("localPort=\(TSAccess.localPort) remotePort=\(TSAccess.remotePort) settings=\(SettingsStore.defaultURL.deletingLastPathComponent().lastPathComponent)")
    }

    static func request() throws {
        guard let lockCall else { throw MediaError("Lock service unavailable.") }
        _ = lockCall()
    }

    static func requireLocked(read: () -> Bool? = state) throws {
        try Task.checkCancellation()
        guard read() == true else { throw MediaError("Lock confirmation lost. Capture blocked.") }
    }

    @MainActor static func secure(read: () -> Bool? = state, lock: () throws -> Void = request,
                                  pause: () async throws -> Void = { try await Task.sleep(for: .milliseconds(50)) }) async throws {
        try Task.checkCancellation()
        guard let locked = read() else { throw MediaError("Session state unavailable.") }
        if !locked { try lock() }
        // Wait out the login-window transition. If lock drops after confirmation,
        // respect a local unlock and cancel this offer instead of locking again.
        var confirmations = 0
        for _ in 0..<60 {
            try Task.checkCancellation()
            guard let current = read(), current || confirmations == 0 else {
                throw MediaError("Unable to confirm a stable lock.")
            }
            if current { confirmations += 1 }
            if confirmations >= 13 { return }
            try await pause()
        }
        throw MediaError("Lock timed out. Capture blocked.")
    }
}

// One instance per new MediaCapture, confined to its serial output queue.
struct FirstPictureGate {
    private enum Phase { case waiting, accepted, rejected }
    private var phase = Phase.waiting
    mutating func allow(read: () -> Bool? = SessionLockGate.state) -> Bool {
        if phase == .waiting { phase = read() == true ? .accepted : .rejected }
        return phase == .accepted
    }
}
