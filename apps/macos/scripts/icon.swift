import AppKit

let size = 1024
let image = NSImage(size: NSSize(width: size, height: size))
image.lockFocus()
let rect = NSRect(x: 42, y: 42, width: 940, height: 940)
let shape = NSBezierPath(roundedRect: rect, xRadius: 250, yRadius: 250)
NSGraphicsContext.saveGraphicsState()
shape.addClip()
let gradient = NSGradient(starting: NSColor(calibratedRed: 0.63, green: 0.48, blue: 1, alpha: 1),
                          ending: NSColor(calibratedRed: 0.28, green: 0.20, blue: 0.68, alpha: 1))!
gradient.draw(in: rect, angle: -45)
NSGraphicsContext.restoreGraphicsState()
NSColor(calibratedWhite: 1, alpha: 0.95).setFill()
let heights: [CGFloat] = [240, 420, 600, 350, 205]
for (index, height) in heights.enumerated() {
    let x = CGFloat(260 + index * 106)
    NSBezierPath(roundedRect: NSRect(x: x, y: (1024 - height) / 2, width: 62, height: height), xRadius: 31, yRadius: 31).fill()
}
image.unlockFocus()
let rep = NSBitmapImageRep(data: image.tiffRepresentation!)!
try rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
