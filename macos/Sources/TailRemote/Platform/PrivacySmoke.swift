import Foundation
import ScreenCaptureKit

@MainActor
enum PrivacySmoke {
    static func run() async throws {
        guard CGPreflightScreenCaptureAccess(), SessionLockGate.state() == false else {
            throw MediaError("Requires capture permission and an unlocked session.")
        }
        let start = ProcessInfo.processInfo.systemUptime
        func stamp(_ step: String) {
            let ms = Int((ProcessInfo.processInfo.systemUptime - start) * 1000)
            print("\(ms)ms \(step) locked=\(SessionLockGate.state() == true)")
        }
        stamp("before request")
        try await SessionLockGate.secure()
        stamp("stable confirmation")
        let panel = try LockPanel()
        do {
            try await panel.waitForCover()
            try SessionLockGate.requireLocked()
            stamp("physical output zero verified")
            let transport = try TailRTCBackend(useSystemAudioCapture: false).makeSession()
            defer { transport.close() }
            let capture = MediaCapture(transport: transport)
            capture.smokeTestOnly = true
            try await capture.prepare(displayID: CGMainDisplayID(), fps: 10,
                limits: CaptureLimits(blockSize: 16, maxBlocksPerFrame: 8192, maxBlocksPerSecond: 245760),
                maxSize: (640,360), showCursor: false)
            guard let stream = capture.stream else { throw MediaError("No capture stream.") }
            defer { _ = capture.detachStream(); capture.removeOutput(from: stream) }
            try SessionLockGate.requireLocked()
            stamp("calling startCapture")
            try await stream.startCapture()
            for _ in 0..<100 {
                if capture.didObserveFrame { break }
                try await Task.sleep(for: .milliseconds(25))
            }
            try await stream.stopCapture()
            guard capture.didObserveFrame, panel.running else { throw MediaError("No approved frame.") }
            try SessionLockGate.requireLocked()
            stamp("first buffer passed lock check, discarded before encoding")
        } catch {
            panel.stop()
            throw error
        }
        panel.stop()
        for _ in 0..<100 where panel.running { try await Task.sleep(for: .milliseconds(25)) }
        guard !panel.running else { throw MediaError("Panel cleanup pending.") }
        try SessionLockGate.requireLocked()
        stamp("helper finished")
    }
}
