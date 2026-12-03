import Foundation
import PDFKit
import AppKit

// usage: swift pdfkit_render.swift <pdf> <outdir> [dpi]
let args = CommandLine.arguments
guard args.count >= 3 else { print("usage: pdfkit_render.swift pdf outdir [dpi]"); exit(2) }
let pdfPath = args[1], outdir = args[2]
let dpi: CGFloat = args.count > 3 ? CGFloat(Double(args[3]) ?? 150) : 150
let scale = dpi/72.0
guard let doc = PDFDocument(url: URL(fileURLWithPath: pdfPath)) else { print("cannot open pdf"); exit(1) }
try? FileManager.default.createDirectory(atPath: outdir, withIntermediateDirectories: true)
for i in 0..<doc.pageCount {
    guard let page = doc.page(at: i) else { continue }
    let bounds = page.bounds(for: .mediaBox)
    let w = Int(bounds.width*scale), h = Int(bounds.height*scale)
    guard w>0,h>0,w<20000,h<20000 else { continue }
    let img = NSImage(size: NSSize(width: w, height: h))
    img.lockFocus()
    NSColor.white.setFill(); NSRect(x:0,y:0,width:w,height:h).fill()
    let ctx = NSGraphicsContext.current!.cgContext
    ctx.scaleBy(x: scale, y: scale)
    ctx.translateBy(x: 0, y: bounds.height)
    ctx.scaleBy(x: 1, y: -1)
    page.draw(with: .mediaBox, to: ctx)
    img.unlockFocus()
    guard let tiff = img.tiffRepresentation,
          let rep = NSBitmapImageRep(data: tiff),
          let png = rep.representation(using: .png, properties: [:]) else { continue }
    let out = String(format: "%@/page-%03d.png", outdir, i+1)
    try? png.write(to: URL(fileURLWithPath: out))
}
print("rendered \(doc.pageCount) pages -> \(outdir)")
