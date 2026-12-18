import SwiftUI
import AppKit
import CryptoKit

enum Ink {
    static let bg = Color(red: 0.064, green: 0.071, blue: 0.10)
    static let side = Color(red: 0.09, green: 0.10, blue: 0.14)
    static let card = Color(red: 0.105, green: 0.115, blue: 0.16)
    static let line = Color.white.opacity(0.09)
    static let text = Color(red: 0.93, green: 0.94, blue: 0.98)
    static let muted = Color(red: 0.59, green: 0.62, blue: 0.72)
    static let accent = Color(red: 0.69, green: 0.61, blue: 1)
    static let mint = Color(red: 0.40, green: 0.83, blue: 0.70)
    static let blue = Color(red: 0.40, green: 0.66, blue: 0.99)
}
struct Panel: ViewModifier {
    func body(content: Content) -> some View {
        content.background(Ink.card, in: RoundedRectangle(cornerRadius: 18))
            .overlay(RoundedRectangle(cornerRadius: 18).stroke(Ink.line, lineWidth: 1))
    }
}
extension View { func panel() -> some View { modifier(Panel()) } }

struct BrandMark: View {
    var size: CGFloat = 36
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: size * 0.28)
                .fill(LinearGradient(colors: [Color(red: 0.57, green: 0.43, blue: 1), Color(red: 0.31, green: 0.24, blue: 0.73)], startPoint: .topLeading, endPoint: .bottomTrailing))
            HStack(spacing: size * 0.055) {
                ForEach(Array([0.28, 0.48, 0.68, 0.40, 0.24].enumerated()), id: \.offset) { _, h in
                    Capsule().fill(.white.opacity(0.96)).frame(width: size * 0.07, height: size * h)
                }
            }
        }.frame(width: size, height: size)
    }
}
final class IconStore {
    static let shared = IconStore()
    private let cache = NSCache<NSString, NSImage>()
    private let directory = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("TempoLens/Icons", isDirectory: true)
    private func location(_ domain: String) -> URL {
        let hash = SHA256.hash(data: Data(domain.lowercased().utf8)).map { String(format: "%02x", $0) }.joined()
        return directory.appendingPathComponent(hash + ".png")
    }
    func store(_ encoded: String, domain: String) {
        guard encoded.count <= 22000, let data = Data(base64Encoded: encoded),
              let image = NSImage(data: data), image.isValid else { return }
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            try data.write(to: location(domain), options: .atomic)
            cache.setObject(image, forKey: domain as NSString)
        } catch {}
    }
    private var captured = Set<String>()
    func capture(_ id: String, running: NSRunningApplication? = nil) {
        let key = "app:" + id
        if captured.contains(key) { return }
        let workspace = NSWorkspace.shared
        let url = running?.bundleURL ?? workspace.urlForApplication(withBundleIdentifier: id)
        guard let icon = running?.icon ?? url.map({ workspace.icon(forFile: $0.path) }) else { return }
        guard let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 48, pixelsHigh: 48,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0),
            let context = NSGraphicsContext(bitmapImageRep: bitmap) else { return }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        icon.draw(in: NSRect(x: 0, y: 0, width: 48, height: 48), from: .zero,
                  operation: .copy, fraction: 1)
        NSGraphicsContext.restoreGraphicsState()
        guard let png = bitmap.representation(using: .png, properties: [:]), png.count <= 16384 else { return }
        store(png.base64EncodedString(), domain: key)
        captured.insert(key)
    }
    func export(_ buckets: [String: Bucket]) -> [String: String] {
        var result: [String: String] = [:]
        let apps = Set(buckets.values.filter { $0.kind == "app" }.map { $0.id })
        for id in apps { capture(id) }
        let sites = Set(buckets.values.filter { $0.kind == "site" }.map { $0.id })
        for domain in apps.sorted().map({ "app:" + $0 }) + sites.sorted() {
            if result.count >= 300 { break }
            if let data = try? Data(contentsOf: location(domain)), data.count <= 16384 {
                result[domain] = data.base64EncodedString()
            }
        }
        return result
    }
    func image(_ domain: String) -> NSImage? {
        if let image = cache.object(forKey: domain as NSString) { return image }
        guard let image = NSImage(contentsOf: location(domain)), image.isValid else { return nil }
        cache.setObject(image, forKey: domain as NSString)
        return image
    }
}
struct ItemIcon: View {
    let row: ActivityRow

    private var resolvedIcon: NSImage? {
        // A merged row can contain several platform identifiers. Try every
        // received icon before falling back to a letter.
        let keys = Array(Set(row.keys)).sorted()
        if row.kind == "app" {
            for key in keys where key.hasPrefix("app:") {
                let id = String(key.dropFirst(4))
                if let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: id) {
                    return NSWorkspace.shared.icon(forFile: url.path)
                }
            }
            for key in keys {
                if let icon = IconStore.shared.image(key) { return icon }
            }
        } else {
            for key in keys where key.hasPrefix("site:") {
                if let icon = IconStore.shared.image(String(key.dropFirst(5))) { return icon }
            }
        }
        return nil
    }

    var body: some View {
        Group {
            if let icon = resolvedIcon {
                Image(nsImage: icon).resizable().scaledToFit()
                    .padding(row.kind == "site" ? 4 : 0)
                    .background(row.kind == "site" ? Color.white.opacity(0.09) : .clear,
                                in: RoundedRectangle(cornerRadius: 9))
            } else {
                ZStack {
                    RoundedRectangle(cornerRadius: 10).fill((row.kind == "site" ? Ink.accent : Ink.blue).opacity(0.15))
                    Text(String(row.name.prefix(1)).uppercased()).font(.system(size: 17, weight: .semibold, design: .rounded))
                        .foregroundStyle(row.kind == "site" ? Ink.accent : Ink.blue)
                }
            }
        }.frame(width: 34, height: 34)
    }
}
func duration(_ seconds: Double) -> String {
    let minutes = Int(max(0, seconds) / 60)
    if minutes >= 60 { return "\(minutes / 60)h \(minutes % 60)m" }
    if minutes > 0 { return "\(minutes)m" }
    return "\(Int(max(0, seconds)))s"
}
struct Eyebrow: View {
    let title: String
    var body: some View {
        Text(title.uppercased()).font(.system(size: 10, weight: .semibold))
            .tracking(1.5).foregroundStyle(Ink.muted)
    }
}
struct StatusDot: View {
    var color: Color = Ink.mint
    var body: some View { Circle().fill(color).frame(width: 7, height: 7).shadow(color: color.opacity(0.45), radius: 4) }
}
