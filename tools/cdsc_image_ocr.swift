// macOS Vision OCR for image attachments (JPG/PNG).
// Usage: swift tools/cdsc_image_ocr.swift <input.jpg> <output_dir>
// Writes <output_dir>/page_01.txt and <output_dir>/ocr_result.json.
import Foundation
import ImageIO
import Vision
import CryptoKit

func sha256(of url: URL) -> String {
    let data = try! Data(contentsOf: url)
    return SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

let args = CommandLine.arguments
guard args.count >= 3 else {
    FileHandle.standardError.write("usage: cdsc_image_ocr <image> <output_dir>\n".data(using: .utf8)!)
    exit(2)
}
let imgURL = URL(fileURLWithPath: args[1])
let outDir = URL(fileURLWithPath: args[2], isDirectory: true)
try! FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)

guard let src = CGImageSourceCreateWithURL(imgURL as CFURL, nil),
      let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
    FileHandle.standardError.write("cannot decode image\n".data(using: .utf8)!)
    exit(1)
}

var langs = ["en-US"]
if #available(macOS 12.0, *) {
    if let supported = try? VNRecognizeTextRequest.supportedRecognitionLanguages(for: .accurate, revision: VNRecognizeTextRequestRevision2),
       let pick = ["ne-NP", "hi-IN", "sa-IN"].first(where: { supported.contains($0) }) {
        langs.append(pick)
    }
}

let req = VNRecognizeTextRequest()
req.recognitionLevel = .accurate
req.usesLanguageCorrection = true
req.recognitionLanguages = langs
let handler = VNImageRequestHandler(cgImage: img, options: [:])
try? handler.perform([req])
let lines = (req.results ?? []).compactMap { $0.topCandidates(1).first?.string }
let text = lines.joined(separator: "\n")
try! text.write(to: outDir.appendingPathComponent("page_01.txt"), atomically: true, encoding: .utf8)

let result: [String: Any] = [
    "tool": "cdsc_image_ocr.swift",
    "tool_version": "macOS Vision VNRecognizeTextRequest rev3 (image)",
    "swift_version": "5.7.2",
    "timestamp_utc": ISO8601DateFormatter().string(from: Date()),
    "source_image": imgURL.path,
    "source_sha256": sha256(of: imgURL),
    "width_px": img.width,
    "height_px": img.height,
    "recognition_languages": langs,
    "chars": text.count,
    "note": "OCR text is extracted content, NOT verified company-specific evidence; requires human/agent review before any admission.",
]
let json = try! JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
try! json.write(to: outDir.appendingPathComponent("ocr_result.json"))
print("OCR complete: \(img.width)x\(img.height) -> \(outDir.path) (\(text.count) chars)")
