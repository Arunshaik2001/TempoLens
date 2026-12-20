import Foundation

func readExactly(_ count: Int) -> Data? {
    var result = Data()
    while result.count < count {
        let chunk = FileHandle.standardInput.readData(ofLength: count - result.count)
        if chunk.isEmpty { return nil }
        result.append(chunk)
    }
    return result
}
func reply(_ object: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: object) else { return }
    var length = UInt32(data.count).littleEndian
    FileHandle.standardOutput.write(Data(bytes: &length, count: 4))
    FileHandle.standardOutput.write(data)
}
if let header = readExactly(4) {
    let length = header.enumerated().reduce(UInt32(0)) { $0 | (UInt32($1.element) << (8 * $1.offset)) }
    if length > 0 && length <= 1_048_576, let data = readExactly(Int(length)),
       let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
       json["type"] as? String == "snapshot",
       ["Brave", "Chrome", "Firefox"].contains(json["browser"] as? String ?? ""),
       json["tabs"] is [Any] {
        let root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("TempoLens/Inbox", isDirectory: true)
        do {
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            let file = root.appendingPathComponent(UUID().uuidString + ".json")
            try data.write(to: file, options: .atomic)
            reply(["ok": true, "platform": "Mac"])
        } catch { reply(["ok": false]) }
    } else { reply(["ok": false]) }
}
