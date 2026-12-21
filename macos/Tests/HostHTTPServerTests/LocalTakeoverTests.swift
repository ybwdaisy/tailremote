import Foundation
import XCTest
@testable import TailRemote

@MainActor
final class LocalTakeoverTests: XCTestCase {
    #if DEBUG
    func testAllViewersRemovedBeforeLastSessionCallback() async throws {
        let engine = MediaEngine()
        let before = engine.controlEpoch
        try engine.validateOffer(before)
        try engine.reserveForTakeoverTest(id: "a", direct: false)
        try engine.reserveForTakeoverTest(id: "b", direct: true)
        try engine.reserveForTakeoverTest(id: "c", direct: false)
        XCTAssertEqual(engine.sessionCount, 3)
        var events: [String] = []
        engine.onSessionCountChanged = { count in events.append("count=\(count)") }
        engine.onAllSessionsClosed = { [weak engine] in
            XCTAssertEqual(engine?.sessionCount, 0)
            XCTAssertNotEqual(engine?.controlEpoch, before)
            events.append("closed")
        }
        engine.takeOverLocally()
        engine.close(sessionID: "a")
        XCTAssertEqual(events, ["count=0","closed"])
        for id in ["a","b","c"] {
            guard case .notFound = engine.sessionAccess(sessionID: id, callerIP: "127.0.0.2", direct: id == "b") else {
                return XCTFail("Old session retained access")
            }
        }
        XCTAssertThrowsError(try engine.validateOffer(before))
        XCTAssertThrowsError(try engine.validateOffer(nil))
        try engine.validateOffer(engine.controlEpoch)
    }
    #endif

    func testOldPageCannotRequestCaptureEvenAfterReconnect() async throws {
        let host = HostController()
        host.directConfig = DirectNetworkConfig(enabled: true, port: 9000, token: "test-only")
        let stale = host.media.controlEpoch
        host.media.takeOverLocally()
        for epoch in [stale, "", "unrelated"] {
            let body = try JSONSerialization.data(withJSONObject: [
                "sdp":"test", "displayID":"1","fps":30,"audio":false,"controlEpoch":epoch
            ])
            let response = await host.handle(HostRequest(method:"POST",path:"/api/offer",body:body,
                local:false,direct:true,directToken:"test-only",clientIP:"127.0.0.2",hostHeader:"example.test:9000"))
            XCTAssertEqual(response.status,409)
            let data = try JSONSerialization.jsonObject(with: response.body) as? [String:Any]
            XCTAssertEqual(data?["code"] as? String,"local-takeover")
            XCTAssertEqual(host.media.sessionCount,0)
        }
    }

    func testInFlightOfferCannotSurviveLocalTakeover() async throws {
        let engine = MediaEngine()
        let prior = engine.controlEpoch
        engine.takeOverLocally()
        do {
            _ = try await engine.answer(controlEpoch:prior, sdp:"test",displayID:0,fps:30,
                                        codec:nil,audio:false,hostIPs:[],viewer:nil,switchDirection:false)
            XCTFail("Stale offer reserved a session")
        } catch is MediaEngine.LocalTakeover {}
        XCTAssertEqual(engine.sessionCount,0)
    }
}
