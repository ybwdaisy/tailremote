import XCTest
@testable import TailRemote

@MainActor
final class SessionLockGateTests: XCTestCase {
    func testDelayedLockRequiresStableConfirmation() async throws {
        var requests = 0, waits = 0
        try await SessionLockGate.secure(read: { waits >= 3 }, lock: { requests += 1 }, pause: { waits += 1 })
        XCTAssertEqual(requests, 1)
        XCTAssertEqual(waits, 15)
    }

    func testAlreadyLockedDoesNotRequestAgain() async throws {
        var waits = 0
        try await SessionLockGate.secure(read: { true }, lock: { XCTFail() }, pause: { waits += 1 })
        XCTAssertEqual(waits, 12)
    }

    func testMissingStateNeverPasses() async {
        do {
            try await SessionLockGate.secure(read: { nil }, lock: { XCTFail() }, pause: { XCTFail() })
            XCTFail()
        } catch { XCTAssertTrue(error is MediaError) }
    }

    func testMissingAPIRejectsUnlocked() async {
        do {
            try await SessionLockGate.secure(read: { false }, lock: { throw MediaError("unavailable") }, pause: { XCTFail() })
            XCTFail()
        } catch { XCTAssertTrue(error is MediaError) }
    }

    func testSuccessfulRequestWithoutSystemConfirmationTimesOut() async {
        var requests = 0, waits = 0
        do {
            try await SessionLockGate.secure(read: { false }, lock: { requests += 1 }, pause: { waits += 1 })
            XCTFail()
        } catch { XCTAssertTrue(error is MediaError) }
        XCTAssertEqual(requests, 1)
        XCTAssertEqual(waits, 60)
    }

    func testLocalUnlockOrLostStateCancelsOffer() async {
        for failure in [false, nil] as [Bool?] {
            var waits = 0
            do {
                try await SessionLockGate.secure(read: { waits == 4 ? failure : true }, lock: { XCTFail() }, pause: { waits += 1 })
                XCTFail()
            } catch { XCTAssertTrue(error is MediaError) }
            XCTAssertEqual(waits, 4)
        }
    }

    func testCancellationDoesNotPass() async {
        do {
            try await SessionLockGate.secure(read: { true }, lock: { XCTFail() }, pause: { throw CancellationError() })
            XCTFail()
        } catch { XCTAssertTrue(error is CancellationError) }
    }

    func testPreCaptureCheckAndFirstPictureDenyLateUnlock() async {
        for failure in [false, nil] as [Bool?] {
            XCTAssertThrowsError(try SessionLockGate.requireLocked(read: { failure }))
            var first = FirstPictureGate()
            XCTAssertFalse(first.allow(read: { failure }))
            XCTAssertFalse(first.allow(read: { true }))
        }
    }

    func testApprovedSessionAllowsRemoteUnlockButReconnectStartsClosed() async throws {
        try SessionLockGate.requireLocked(read: { true })
        var session = FirstPictureGate()
        XCTAssertTrue(session.allow(read: { true }))
        XCTAssertTrue(session.allow(read: { false }))
        var next = FirstPictureGate()
        XCTAssertFalse(next.allow(read: { false }))
    }

    func testIndependentConfiguration() async {
        XCTAssertEqual(TSAccess.localPort, 17582)
        XCTAssertEqual(TSAccess.remotePort, 7444)
        XCTAssertEqual(SettingsStore.defaultURL.deletingLastPathComponent().lastPathComponent, "TailRemoteLock")
        XCTAssertEqual(LocalKeyStore.defaultURL.deletingLastPathComponent().lastPathComponent, "TailRemoteLock")
    }

    func testOldRouteDoesNotAuthorizeAnotherOrigin() async throws {
        let original: [String:Any] = ["Handlers": ["/": ["Proxy": "http://127.0.0.1:17581"]]]
        let authority = "example.invalid:7444"
        let existing: [String:Any] = ["TCP": ["7443": ["HTTPS": true]], "Web": ["example.invalid:7443": original]]
        XCTAssertEqual(try TSAccess.evaluateServeConfig(existing, authority: authority), .needsConfigure)
        XCTAssertThrowsError(try TSAccess.evaluateServeConfig(["Web": [authority: original]], authority: authority))
        XCTAssertThrowsError(try TSAccess.evaluateServeConfig(["AllowFunnel": [authority: true]], authority: authority))
    }
}
