// Draws the app icon (1024x1024 PNG): navy rounded square with a small branch graph.
import Cocoa

let size: CGFloat = 1024
let img = NSImage(size: NSSize(width: size, height: size))
img.lockFocus()
let navy = NSColor(red: 0.04, green: 0.24, blue: 0.43, alpha: 1)
let red = NSColor(red: 0.85, green: 0.20, blue: 0.20, alpha: 1)
let rect = NSRect(x: 100, y: 100, width: 824, height: 824)
navy.setFill()
NSBezierPath(roundedRect: rect, xRadius: 185, yRadius: 185).fill()

// Main line with a branch.
NSColor.white.setStroke()
let line = NSBezierPath(); line.lineWidth = 46; line.lineCapStyle = .round
line.move(to: NSPoint(x: 380, y: 250)); line.line(to: NSPoint(x: 380, y: 774))
line.stroke()
let branch = NSBezierPath(); branch.lineWidth = 46; branch.lineCapStyle = .round
branch.move(to: NSPoint(x: 380, y: 400))
branch.curve(to: NSPoint(x: 650, y: 640), controlPoint1: NSPoint(x: 380, y: 560), controlPoint2: NSPoint(x: 650, y: 480))
branch.stroke()

func dot(_ x: CGFloat, _ y: CGFloat, _ c: NSColor) {
    let r: CGFloat = 70
    c.setFill(); NSColor.white.setStroke()
    let p = NSBezierPath(ovalIn: NSRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r))
    p.lineWidth = 30; p.fill(); p.stroke()
}
dot(380, 250, navy); dot(380, 774, navy); dot(650, 680, red)
img.unlockFocus()

let rep = NSBitmapImageRep(data: img.tiffRepresentation!)!
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
