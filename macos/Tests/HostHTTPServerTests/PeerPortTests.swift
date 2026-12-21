import Foundation
import XCTest
@testable import TailRemote

final class PeerPortTests: XCTestCase {
    private func node(online: Bool = true, os: String = "macOS") -> TSAccess.Node {
        TSAccess.Node(dictionary: ["ID": "peer", "DNSName": "peer.example.", "OS": os, "Online": online])!
    }

    private actor Server {
        var requests: [URLRequest] = []
        let ports: Set<Int>
        let wrongService: Bool

        init(_ ports: Set<Int>, wrongService: Bool = false) {
            self.ports = ports
            self.wrongService = wrongService
        }

        func fetch(_ request: URLRequest) throws -> (Data, URLResponse) {
            requests.append(request)
            let url = try XCTUnwrap(request.url)
            XCTAssertEqual(url.host, "peer.example")
            XCTAssertEqual(url.scheme, "https")
            let body: String
            if request.httpMethod == "POST" {
                XCTAssertEqual(url.path, "/api/control-state")
                XCTAssertEqual(request.value(forHTTPHeaderField: "Origin"), "https://peer.example:7443")
                body = #"{"viewing":false}"#
            } else {
                XCTAssertEqual(url.path, "/api/device")
                if ports.contains(url.port!) {
                    body = #"{"service":"tailremote","name":"Mini","viewing":true}"#
                } else if wrongService {
                    body = #"{"service":"another","name":"Other"}"#
                } else {
                    throw URLError(.cannotConnectToHost)
                }
            }
            return (Data(body.utf8), HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
    }

    func testLockPreferredWithoutDuplicate() async {
        for ports: Set<Int> in [[7444], [7443, 7444]] {
            let server = Server(ports)
            let peer = await PeerDiscovery.probe(node()) { try await server.fetch($0) }
            XCTAssertEqual(peer?.url?.port, 7444)
            let requests = await server.requests
            XCTAssertEqual(requests.count, 1)
        }
    }

    func testOfficialPeerAfterRefusalOrOtherService() async {
        for wrong in [false, true] {
            let server = Server([7443], wrongService: wrong)
            let peer = await PeerDiscovery.probe(node()) { try await server.fetch($0) }
            XCTAssertEqual(peer?.url?.absoluteString, "https://peer.example:7443")
            XCTAssertEqual(peer?.name, "Mini")
            XCTAssertEqual(node().url?.port, 7444)
            let requests = await server.requests
            XCTAssertEqual(requests.map { $0.url?.port }, [7444, 7443])
        }
    }

    func testOnlyIdentifiedPeerCanReceiveSwitch() async throws {
        let server = Server([7443])
        try await PeerDiscovery.verifyDirection(node(), switchDirection: true) { try await server.fetch($0) }
        let requests = await server.requests
        XCTAssertEqual(requests.map { $0.httpMethod }, ["GET", "GET", "POST"])
        XCTAssertEqual(requests.last?.url?.port, 7443)
        let unknown = Server([], wrongService: true)
        try await PeerDiscovery.verifyDirection(node(), switchDirection: true) { try await unknown.fetch($0) }
        let probes = await unknown.requests
        XCTAssertEqual(probes.map { $0.httpMethod }, ["GET", "GET"])
    }

    func testReverseSessionOnOfficialPeer() async throws {
        let server = Server([7443])
        do {
            try await PeerDiscovery.verifyDirection(node(), switchDirection: false) { try await server.fetch($0) }
            XCTFail("Expected reverse control warning")
        } catch is ReverseControlActive {}
        let requests = await server.requests
        XCTAssertEqual(requests.map { $0.httpMethod }, ["GET", "GET"])
    }

    func testPhoneSkipsPeerProbes() async throws {
        let server = Server([])
        try await PeerDiscovery.verifyDirection(node(os: "iOS"), switchDirection: false) { try await server.fetch($0) }
        let requests = await server.requests
        XCTAssertTrue(requests.isEmpty)
    }

    func testOfflineCacheKeepsPortAndUsesCurrentDNS() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let file = folder.appendingPathComponent("settings.json")
        let lan = LANInterface(mac: "AA:BB:CC:DD:EE:FF", ip: "192.0.2.1", broadcast: "192.0.2.255", subnet: "")
        WakeOnLAN.cacheOnlinePeers([DesktopPeer(id: "peer", name: "Mini", available: true,
                                              url: URL(string: "https://old.example:7443"), lan: [lan])], to: file)
        let peers = try PeerDiscovery.discoverSync(recent: [:], nodes: [node(online: false)], wolCacheURL: file)
        XCTAssertEqual(peers.first?.url?.absoluteString, "https://peer.example:7443")
        XCTAssertEqual(peers.first?.available, false)
        XCTAssertNil(node().peerURL(port: 9999))
    }
}
