import Foundation
import Darwin

@MainActor
final class LockPanel {
    private let process = Process()
    private let lifetime = Pipe()
    private let status = Pipe()
    private var ready = false
    private var stopped = false
    private var local = false
    private var reader: Task<Void, Never>?
    var running: Bool { process.isRunning }
    var failed: (() -> Void)?
    var lockedForTakeover: (() -> Void)?

    init() throws {
        process.executableURL = Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers/LockPanel")
        process.arguments = ["--session"]
        process.standardInput = lifetime
        process.standardOutput = status
        let fd = status.fileHandleForReading.fileDescriptor
        guard fcntl(fd, F_SETFL, O_NONBLOCK) == 0 else { throw MediaError("Privacy pipe unavailable.") }
        try process.run()
        // Only one reader, including when several offers wait for the panel.
        // Keep listening after R. L is emitted only once macOS confirms lock.
        reader = Task { @MainActor [weak self] in
            while !Task.isCancelled, self?.receive() == true {
                try? await Task.sleep(for: .milliseconds(12))
            }
        }
    }

    private func receive() -> Bool {
        guard !stopped else { return false }
        var value: UInt8 = 0
        let count = Darwin.read(status.fileHandleForReading.fileDescriptor, &value, 1)
        if count < 0 && (errno == EAGAIN || errno == EINTR) && process.isRunning { return true }
        if count == 1 && value == 82 { ready = true; return true }
        local = true
        if count == 1 && value == 76 { lockedForTakeover?() }
        else { failed?() }
        return false
    }

    func waitForCover() async throws {
        for _ in 0..<40 {
            try Task.checkCancellation()
            guard !local, !stopped, process.isRunning else { break }
            if ready { return }
            try await Task.sleep(for: .milliseconds(25))
        }
        throw MediaError("Physical privacy cover unavailable. Capture blocked.")
    }

    // EOF is the acknowledgement to reveal. Call only once all sessions
    // have finished shutting down, never in response to L alone.
    func stop() {
        stopped = true
        reader?.cancel()
        reader = nil
        try? lifetime.fileHandleForWriting.close()
    }
}
