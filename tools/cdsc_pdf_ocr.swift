// macOS Vision OCR for scanned PDFs (Quartz rasterize + VNRecognizeTextRequest).
// Usage: swift tools/cdsc_pdf_ocr.swift <input.pdf> <output_dir> [dpi]
// Writes <output_dir>/page_<n>.txt and <output_dir>/ocr_result.json.
// No external dependencies; requires macOS 10.15+.
import Foundation
import Quartz
import Vision
import CryptoKit

func sha256(of url: URL) -> String {
    let data = try! Data(contentsOf: url)
    return SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

let args = CommandLine.arguments
guard args.count >= 3 else {
    FileHandle.standardError.write("usage: cdsc_pdf_ocr <input.pdf> <output_dir> [dpi]\n".data(using: .utf8)!)
    exit(2)
}
let pdfURL = URL(fileURLWithPath: args[1])
let outDir = URL(fileURLWithPath: args[2], isDirectory: true)
let dpi = args.count > 3 ? Double(args[3])! : 300.0
try! FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)

guard let doc = CGPDFDocument(pdfURL as CFURL) else {
    FileHandle.standardError.write("cannot open PDF\n".data(using: .utf8)!)
    exit(1)
}
let pageCount = doc.numberOfPages
let scale = dpi / 72.0

// pick best available recognition languages (Devanagari for Nepali text)
var langs = ["en-US"]
if #available(macOS 12.0, *) {
    if let supported = try? VNRecognizeTextRequest.supportedRecognitionLanguages(for: .accurate, revision: VNRecognizeTextRequestRevision2),
       let pick = ["ne-NP", "hi-IN", "sa-IN"].first(where: { supported.contains($0) }) {
        langs.append(pick)
    }
}

var pages: [[String: Any]] = []
for p in 1...pageCount {
    guard let page = doc.page(at: p) else { continue }
    let bounds = page.getBoxRect(.mediaBox)
    let w = Int(bounds.width * scale), h = Int(bounds.height * scale)
    guard let ctx = CGContext(data: nil, width: w, height: h,
                              bitsPerComponent: 8, bytesPerRow: 0,
                              space: CGColorSpaceCreateDeviceRGB(),
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { continue }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    ctx.scaleBy(x: scale, y: scale)
    ctx.drawPDFPage(page)
    guard let img = ctx.makeImage() else { continue }

    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = true
    req.recognitionLanguages = langs
    let handler = VNImageRequestHandler(cgImage: img, options: [:])
    try? handler.perform([req])
    let lines = (req.results ?? []).compactMap { $0.topCandidates(1).first?.string }
    let text = lines.joined(separator: "\n")
    let fname = String(format: "page_%02d.txt", p)
    try! text.write(to: outDir.appendingPathComponent(fname), atomically: true, encoding: .utf8)
    pages.append(["page": p, "text_file": fname, "chars": text.count,
                  "width_px": w, "height_px": h])
}

let result: [String: Any] = [
    "tool": "cdsc_pdf_ocr.swift",
    "tool_version": "macOS Vision VNRecognizeTextRequest rev3",
    "swift_version": "5.7.2",
    "timestamp_utc": ISO8601DateFormatter().string(from: Date()),
    "source_pdf": pdfURL.path,
    "source_sha256": sha256(of: pdfURL),
    "dpi": dpi,
    "recognition_languages": langs,
    "page_count": pageCount,
    "pages": pages,
    "note": "OCR text is extracted content, NOT verified company-specific evidence; requires human/agent review before any admission.",
]
let json = try! JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
try! json.write(to: outDir.appendingPathComponent("ocr_result.json"))
print("OCR complete: \(pageCount) page(s) -> \(outDir.path)")
