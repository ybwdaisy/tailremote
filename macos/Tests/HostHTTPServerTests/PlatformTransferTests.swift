import AppKit
import Foundation
import XCTest
@testable import TailRemote

@MainActor
final class PlatformTransferTests: XCTestCase {
    // Never change the user's pasteboard, including during a live remote session.
    private var pb: NSPasteboard!

    override func setUp() async throws {
        pb = NSPasteboard.withUniqueName()
    }

    override func tearDown() async throws {
        pb.releaseGlobally()
        pb = nil
    }

    private func decodeEvent(_ json: String) throws -> [String: Any] {
        let data = Data(json.utf8)
        return try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
    }

    func testPollEmitsClipboardRichForImagePasteboard() throws {
        let transfer = PlatformTransfer()
        transfer.pasteboard = pb
        var events: [String] = []
        transfer.onClipboardEvent = { events.append($0) }

        pb.clearContents()
        // Minimal 1x1 PNG header bytes
        let png = Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
        XCTAssertTrue(pb.setData(png, forType: .png))

        transfer.pollPasteboard()
        XCTAssertEqual(events.count, 1)
        let payload = try decodeEvent(events[0])
        XCTAssertEqual(payload["type"] as? String, "clipboard-rich")
    }

    func testPollEmitsClipboardRichForHtmlWithImageAndFallbackText() throws {
        let transfer = PlatformTransfer()
        transfer.pasteboard = pb
        var events: [String] = []
        transfer.onClipboardEvent = { events.append($0) }

        pb.clearContents()
        let html = #"hello<b>rich</b><img src="data:image/png;base64,iVBORw0KGgo=">"#
        XCTAssertTrue(pb.setString(html, forType: .html))
        XCTAssertTrue(pb.setString("hellorich", forType: .string))

        transfer.pollPasteboard()
        XCTAssertEqual(events.count, 1)
        let payload = try decodeEvent(events[0])
        XCTAssertEqual(payload["type"] as? String, "clipboard-rich")
        XCTAssertNil(payload["text"])
    }

    func testPollEmitsClipboardTextForPlainHtmlWithoutMedia() throws {
        let transfer = PlatformTransfer()
        transfer.pasteboard = pb
        var events: [String] = []
        transfer.onClipboardEvent = { events.append($0) }

        pb.clearContents()
        XCTAssertTrue(pb.setString("<b>hello</b>", forType: .html))
        XCTAssertTrue(pb.setString("hello", forType: .string))

        transfer.pollPasteboard()
        XCTAssertEqual(events.count, 1)
        let payload = try decodeEvent(events[0])
        XCTAssertEqual(payload["type"] as? String, "clipboard-text")
        XCTAssertEqual(payload["text"] as? String, "hello")
    }

    func testSetClipboardContentPreservesHtmlAndTextViaController() async throws {
        let controller = HostController()
        controller.transfer.pasteboard = pb
        var events: [String] = []
        controller.transfer.onClipboardEvent = { events.append($0) }

        let html = #"hello<b>rich</b><img src="data:image/png;base64,iVBORw0KGgo=">"#
        let body = try JSONSerialization.data(withJSONObject: ["html": html, "text": "hellorich"])
        let req = HostRequest(
            method: "POST",
            path: "/api/clipboard",
            body: body,
            local: true,
            direct: false,
            directToken: nil,
            clientIP: "127.0.0.1",
            hostHeader: "127.0.0.1"
        )
        let res = await controller.handle(req)
        XCTAssertEqual(res.status, 200)

        XCTAssertEqual(pb.string(forType: .html), html)
        XCTAssertEqual(pb.string(forType: .string), "hellorich")

        // Polling emits no event for the preceding API write.
        controller.transfer.pollPasteboard()
        XCTAssertTrue(events.isEmpty)
    }

    func testPollEmitsMultiFileClipboardBatchAndSkipsDirsAndEmptyFiles() async throws {
        let tmp = FileManager.default.temporaryDirectory
            .appendingPathComponent("tailremote-multi-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: tmp, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: tmp) }

        let dirURL = tmp.appendingPathComponent("subdir", isDirectory: true)
        try FileManager.default.createDirectory(at: dirURL, withIntermediateDirectories: true)
        let emptyURL = tmp.appendingPathComponent("empty.txt")
        try Data().write(to: emptyURL)
        let file1 = tmp.appendingPathComponent("one.txt")
        try Data("alpha".utf8).write(to: file1)
        let file2 = tmp.appendingPathComponent("two.bin")
        try Data("beta123".utf8).write(to: file2)

        let transfer = PlatformTransfer()
        transfer.pasteboard = pb
        var events: [String] = []
        let ready = expectation(description: "files exported")
        transfer.onClipboardEvent = { events.append($0); ready.fulfill() }

        pb.clearContents()
        XCTAssertTrue(pb.writeObjects([dirURL as NSURL, emptyURL as NSURL, file1 as NSURL, file2 as NSURL]))

        transfer.pollPasteboard()
        await fulfillment(of: [ready], timeout: 3)
        XCTAssertEqual(events.count, 1)
        guard !events.isEmpty else { return }
        let payload = try decodeEvent(events[0])
        XCTAssertEqual(payload["type"] as? String, "clipboard-file")
        XCTAssertEqual(payload["name"] as? String, "one.txt")
        let files = try XCTUnwrap(payload["files"] as? [[String: Any]])
        XCTAssertEqual(files.count, 2)
        XCTAssertEqual(files[0]["name"] as? String, "one.txt")
        XCTAssertEqual(files[1]["name"] as? String, "two.bin")

        for item in files {
            let token = try XCTUnwrap(item["token"] as? String)
            let entry = try XCTUnwrap(transfer.download(for: token))
            XCTAssertEqual(entry.name, item["name"] as? String)
        }
    }

    func testFilePromptLeavesMainActorResponsive() async throws {
        let waiting = expectation(description: "waiting for permission")
        let delivered = expectation(description: "permission granted")
        let permission = DispatchSemaphore(value: 0)
        let transfer = PlatformTransfer { url in
            XCTAssertFalse(Thread.isMainThread)
            waiting.fulfill()
            guard permission.wait(timeout: .now() + 3) == .success else {
                XCTFail("Main actor could not respond during file check")
                return nil
            }
            return .init(url: url, name: url.lastPathComponent, size: 5)
        }
        transfer.pasteboard = pb
        var event: String?
        transfer.onClipboardEvent = { event = $0; delivered.fulfill() }
        pb.clearContents()
        XCTAssertTrue(pb.setString("file:///tmp/example.txt", forType: .fileURL))
        transfer.pollPasteboard()
        await fulfillment(of: [waiting], timeout: 2)
        XCTAssertNil(event)
        // Only the main actor can release this simulated permission prompt.
        permission.signal()
        await fulfillment(of: [delivered], timeout: 2)
        let payload = try decodeEvent(XCTUnwrap(event))
        XCTAssertEqual(payload["type"] as? String, "clipboard-file")
        XCTAssertEqual(payload["name"] as? String, "example.txt")
    }

    func testStaleFileResultsAreDiscarded() async throws {
        enum Change: CaseIterable { case newCopy, remoteWrite, disconnect, timeout }
        for change in Change.allCases {
            let waiting = expectation(description: "file check started")
            let finished = expectation(description: "file check released")
            let stale = expectation(description: "no stale event after \(change)")
            stale.isInverted = true
            let permission = DispatchSemaphore(value: 0)
            let transfer = PlatformTransfer(fileScanTimeout: change == .timeout ? 0.15 : 60) { url in
                waiting.fulfill()
                XCTAssertEqual(permission.wait(timeout: .now() + 3), .success)
                finished.fulfill()
                return .init(url: url, name: "old.txt", size: 3)
            }
            transfer.pasteboard = pb
            transfer.onClipboardEvent = { _ in stale.fulfill() }
            pb.clearContents()
            XCTAssertTrue(pb.setString("file:///tmp/old.txt", forType: .fileURL))
            transfer.pollPasteboard()
            await fulfillment(of: [waiting], timeout: 2)
            switch change {
            case .newCopy:
                // Change arrives before the next poll.
                pb.clearContents()
                XCTAssertTrue(pb.setString("new copy", forType: .string))
            case .remoteWrite:
                try transfer.setClipboardText("remote")
            case .disconnect:
                transfer.setWatching(false)
            case .timeout:
                try await Task.sleep(nanoseconds: 300_000_000)
            }
            permission.signal()
            await fulfillment(of: [finished], timeout: 2)
            await fulfillment(of: [stale], timeout: 0.15)
        }
    }

    func testPollAndClipboardTextSkipConcealedAndTransientPasteboard() throws {
        let transfer = PlatformTransfer()
        transfer.pasteboard = pb
        var events: [String] = []
        transfer.onClipboardEvent = { events.append($0) }

        for marker in ["org.nspasteboard.ConcealedType", "org.nspasteboard.TransientType"] {
            pb.clearContents()
            let item = NSPasteboardItem()
            item.setString("super-secret-password", forType: .string)
            item.setData(Data(), forType: NSPasteboard.PasteboardType(marker))
            XCTAssertTrue(pb.writeObjects([item]))

            transfer.pollPasteboard()
            XCTAssertTrue(events.isEmpty, "expected \(marker) pasteboard to be skipped")
            XCTAssertEqual(transfer.clipboardText(), "")
        }

        // Normal text copied immediately afterward syncs cleanly.
        pb.clearContents()
        XCTAssertTrue(pb.setString("plain-after-secret", forType: .string))
        transfer.pollPasteboard()
        XCTAssertEqual(events.count, 1)
        let payload = try decodeEvent(events[0])
        XCTAssertEqual(payload["type"] as? String, "clipboard-text")
        XCTAssertEqual(payload["text"] as? String, "plain-after-secret")
        XCTAssertEqual(transfer.clipboardText(), "plain-after-secret")
    }

    func testSanitizeFilenameStripsBidiControlsAndPreservesUnicode() throws {
        XCTAssertEqual(PlatformTransfer.sanitizeFilename("invoice_\u{202E}gpj.exe"), "invoice_gpj.exe")

        let allBidi = "\u{061C}\u{200E}\u{200F}\u{202A}\u{202B}\u{202C}\u{202D}\u{202E}\u{2066}\u{2067}\u{2068}\u{2069}"
        XCTAssertEqual(PlatformTransfer.sanitizeFilename("a\(allBidi)b.txt"), "ab.txt")
        XCTAssertTrue(PlatformTransfer.sanitizeFilename("\u{202E}").hasPrefix("file-"))

        XCTAssertEqual(PlatformTransfer.sanitizeFilename("测试_ملف.txt"), "测试_ملف.txt")
        XCTAssertEqual(PlatformTransfer.sanitizeFilename("photo_🎉_café.png"), "photo_🎉_café.png")

        XCTAssertEqual(
            PlatformTransfer.parseSafeRelativePath("dir/invoice_\u{202E}gpj.exe", percentDecode: false),
            ["dir", "invoice_gpj.exe"]
        )
        XCTAssertEqual(
            PlatformTransfer.parseSafeRelativePath("dir/测试_ملف.txt", percentDecode: false),
            ["dir", "测试_ملف.txt"]
        )
        XCTAssertNil(PlatformTransfer.parseSafeRelativePath("dir/.\u{202E}.", percentDecode: false))
        XCTAssertNil(PlatformTransfer.parseSafeRelativePath("dir/\u{202E}", percentDecode: false))

        let tmp = FileManager.default.temporaryDirectory
            .appendingPathComponent("tailremote-bidi-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: tmp, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: tmp) }

        let transfer = PlatformTransfer()
        transfer.pasteboard = pb
        let r1 = try transfer.createUploadFile(
            filename: "invoice_\u{202E}gpj.exe",
            destination: "downloads",
            baseDirectoryOverride: tmp
        )
        try r1.handle?.close()
        XCTAssertEqual(r1.url.lastPathComponent, "invoice_gpj.exe")

        let r2 = try transfer.createUploadFile(
            filename: "测试_ملف.txt",
            destination: "downloads",
            baseDirectoryOverride: tmp
        )
        try r2.handle?.close()
        XCTAssertEqual(r2.url.lastPathComponent, "测试_ملف.txt")
    }
}
