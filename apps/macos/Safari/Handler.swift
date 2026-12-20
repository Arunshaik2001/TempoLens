import Foundation
import SafariServices

@objc(TempoLensSafariHandler)
final class TempoLensSafariHandler: NSObject, NSExtensionRequestHandling {
    func beginRequest(with context: NSExtensionContext) {
        let response = NSExtensionItem()
        var result: [String: Any] = ["ok": false, "error": "Open the signed TempoLens app."]
        defer {
            response.userInfo = [SFExtensionMessageKey: result]
            context.completeRequest(returningItems: [response])
        }
        guard let input = context.inputItems.first as? NSExtensionItem,
              var payload = input.userInfo?[SFExtensionMessageKey] as? [String: Any],
              payload["type"] as? String == "snapshot", payload["browser"] as? String == "Safari",
              payload["tabs"] is [Any],
              let group = Bundle.main.object(forInfoDictionaryKey: "TempoLensGroup") as? String,
              let root = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) else { return }
        if #available(macOS 14, *), let profile = input.userInfo?[SFExtensionProfileKey] as? UUID {
            payload["profile"] = profile.uuidString
        }
        let inbox = root.appendingPathComponent("SafariInbox", isDirectory: true)
        guard let data = try? JSONSerialization.data(withJSONObject: payload), data.count <= 1_048_576,
              FileManager.default.fileExists(atPath: inbox.path) else { return }
        do {
            try data.write(to: inbox.appendingPathComponent(UUID().uuidString + ".json"), options: .atomic)
            result = ["ok": true, "platform": "Mac"]
        } catch { result["error"] = "Cannot reach the shared Safari inbox." }
    }
}
