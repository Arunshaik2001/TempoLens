import SwiftUI
import AppKit
import CryptoKit

enum Ink {
    private static func adaptive(_ dark: (Double, Double, Double), _ light: (Double, Double, Double)) -> Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            let rgb = isDark ? dark : light
            return NSColor(srgbRed: rgb.0, green: rgb.1, blue: rgb.2, alpha: 1)
        })
    }
    static let badge = adaptive((0.82, 0.855, 0.93), (1, 1, 1))
    static let selection = adaptive((0.242, 0.207, 0.390), (0.906, 0.882, 1.000))
    static let bg = adaptive((0.0471, 0.0627, 0.1020), (1, 1, 1))
    static let side = adaptive((0.0784, 0.0980, 0.1608), (0.969, 0.973, 0.980))
    static let card = adaptive((0.1098, 0.1373, 0.2000), (1, 1, 1))
    static let line = adaptive((0.2078, 0.2510, 0.3490), (0.847, 0.867, 0.902))
    static let text = adaptive((0.9529, 0.9608, 0.9882), (0.094, 0.125, 0.169))
    static let muted = adaptive((0.7137, 0.7569, 0.8431), (0.349, 0.396, 0.475))
    static let accent = adaptive((0.7333, 0.6549, 1.0000), (0.357, 0.235, 0.769))
    static let mint = adaptive((0.3843, 0.8745, 0.7490), (0.031, 0.478, 0.357))
    static let blue = adaptive((0.4902, 0.7922, 1.0000), (0.078, 0.345, 0.651))
    static let tooltip = adaptive((0.12, 0.14, 0.19), (1, 1, 1))
    static let tooltipText = adaptive((1, 1, 1), (0.094, 0.125, 0.169))
}
// Resolve against the view environment so a manual appearance override
// also works when the system is using the other color scheme.
struct DashboardCanvas: View {
    @Environment(\.colorScheme) private var scheme
    @Environment(\.colorSchemeContrast) private var contrast
    var body: some View {
        ZStack {
            Ink.bg
            if scheme == .dark && contrast == .standard {
                RadialGradient(colors: [Ink.accent.opacity(0.11), .clear],
                               center: .topLeading, startRadius: 0, endRadius: 640)
                RadialGradient(colors: [Ink.blue.opacity(0.075), .clear],
                               center: .bottomTrailing, startRadius: 0, endRadius: 580)
            }
        }
    }
}

struct Panel: ViewModifier {
    @Environment(\.colorScheme) private var scheme
    @Environment(\.colorSchemeContrast) private var contrast
    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: 18)
        let night = scheme == .dark
        let strong = contrast == .increased
        content.background {
            shape.fill(Ink.card)
                .overlay {
                    if night && !strong {
                        shape.fill(LinearGradient(colors: [.white.opacity(0.028), .black.opacity(0.10)],
                                                  startPoint: .topLeading, endPoint: .bottomTrailing))
                    }
                }
                .shadow(color: night && !strong ? .black.opacity(0.18) : .clear, radius: 8, y: 4)
        }
        .overlay(shape.stroke(night && strong ? Ink.muted : Ink.line, lineWidth: 1))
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
    private var encodedCache: [String: String] = [:]
    private var retryAfter: [String: Date] = [:]
    private var captureRetryAfter: [String: Date] = [:]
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
            let destination = location(domain)
            if (try? Data(contentsOf: destination)) != data {
                try data.write(to: destination, options: .atomic)
                cache.setObject(image, forKey: domain as NSString)
            }
            encodedCache[domain.lowercased()] = encoded
            retryAfter.removeValue(forKey: domain.lowercased())
        } catch {}
    }
    private var captured = Set<String>()
    func capture(_ id: String, running: NSRunningApplication? = nil) {
        let key = "app:" + id
        if captured.contains(key) { return }
        if let retry = captureRetryAfter[key.lowercased()], retry > Date() { return }
        // Avoid repeated icon lookups for missing applications.
        captureRetryAfter[key.lowercased()] = Date().addingTimeInterval(3600)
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
        captureRetryAfter.removeValue(forKey: key.lowercased())
    }
    private func encodedIcon(_ domain: String) -> String? {
        let key = domain.lowercased()
        if let cached = encodedCache[key] { return cached }
        if let retry = retryAfter[key], retry > Date() { return nil }
        guard let data = try? Data(contentsOf: location(domain)), data.count <= 16384 else {
            retryAfter[key] = Date().addingTimeInterval(3600)
            return nil
        }
        let encoded = data.base64EncodedString()
        encodedCache[key] = encoded
        return encoded
    }
    func export(_ buckets: [String: Bucket], inventory: [InstalledApp], limit: Int? = nil) -> [String: String] {
        var result: [String: String] = [:]
        let apps = Set(buckets.values.filter { $0.kind == "app" }.map { $0.id } + inventory.map { $0.id })
        let sites = Set(buckets.values.filter { $0.kind == "site" }.map { $0.id })
        for domain in sites.sorted() + apps.sorted().map({ "app:" + $0 }) {
            if let limit = limit, result.count >= limit { break }
            if domain.hasPrefix("app:") && encodedIcon(domain) == nil {
                capture(String(domain.dropFirst(4)))
            }
            if let encoded = encodedIcon(domain) { result[domain] = encoded }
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
    @Environment(\.colorScheme) private var scheme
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
                    .background(row.kind == "site" ? Ink.badge.opacity(scheme == .dark ? 1 : 0.09) : .clear,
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

func exactDuration(_ value: Double) -> String {
    let seconds = Int(max(0, value))
    let hours = seconds / 3600
    let minutes = (seconds % 3600) / 60
    return (hours > 0 ? "\(hours)h " : "") + (hours > 0 || minutes > 0 ? "\(minutes)m " : "") + "\(seconds % 60)s"
}

enum TempoMotion {
    static func selection(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .timingCurve(0.22, 0.75, 0.22, 1, duration: 0.46)
    }
}

struct SmoothSwitchStyle: ToggleStyle {
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var hovering = false

    func makeBody(configuration: Configuration) -> some View {
        Button {
            withAnimation(TempoMotion.selection(reduceMotion: reduceMotion)) {
                configuration.isOn.toggle()
            }
        } label: {
            HStack(spacing: 10) {
                configuration.label
                Spacer(minLength: 4)
                ZStack {
                    Capsule()
                        .fill(configuration.isOn ? Ink.accent : Ink.line)
                    Capsule()
                        .stroke(configuration.isOn ? Ink.accent.opacity(0.7) : Ink.muted.opacity(0.3), lineWidth: 1)
                    Circle()
                        .fill(scheme == .dark && configuration.isOn ? Ink.bg : Color.white)
                        .shadow(color: .black.opacity(0.18), radius: 2, y: 1)
                        .frame(width: 18, height: 18)
                        .offset(x: configuration.isOn ? 10 : -10)
                }
                .frame(width: 42, height: 24)
                .scaleEffect(hovering && !reduceMotion ? 1.04 : 1)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.22), value: hovering)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
        .accessibilityRepresentation {
            Toggle(isOn: configuration.$isOn) { configuration.label }.toggleStyle(.switch)
        }
    }
}

struct SmoothSegments<Value: Hashable>: View {
    @Environment(\.colorScheme) private var scheme
    let titles: [(String, Value)]
    @Binding var selection: Value
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Namespace private var indicator

    var body: some View {
        HStack(spacing: 3) {
            ForEach(titles.indices, id: \.self) { index in
                let item = titles[index]
                Button {
                    withAnimation(TempoMotion.selection(reduceMotion: reduceMotion)) {
                        selection = item.1
                    }
                } label: {
                    Text(item.0)
                        .font(.system(size: 12, weight: selection == item.1 ? .semibold : .medium))
                        .foregroundStyle(selection == item.1 ? Ink.text : Ink.muted)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 7)
                        .background {
                            if selection == item.1 {
                                RoundedRectangle(cornerRadius: 7)
                                    .fill(scheme == .dark ? Ink.selection : Ink.accent.opacity(0.19))
                                    .overlay(RoundedRectangle(cornerRadius: 7).stroke(Ink.accent.opacity(0.25)))
                                    .matchedGeometryEffect(id: "selection", in: indicator)
                            }
                        }
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(selection == item.1 ? .isSelected : [])
            }
        }
        .padding(4)
        .background(Ink.side, in: RoundedRectangle(cornerRadius: 10))
    }
}
