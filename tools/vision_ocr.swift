import Foundation
import Vision
import AppKit

// usage: swift vision_ocr.swift <image.png> [lang: en-US]
// prints TSV: page-line \t confidence \t text  (one per recognized line)
let args = CommandLine.arguments
guard args.count >= 2 else { print("usage: vision_ocr.swift img [langs]"); exit(2) }
let path = args[1]
let langs = args.count > 2 ? args[2].split(separator: ",").map(String.init) : ["en-US"]
guard let img = NSImage(contentsOfFile: path),
      let tiff = img.tiffRepresentation,
      let rep = NSBitmapImageRep(data: tiff),
      let cg = rep.cgImage else { print("cannot load image"); exit(1) }
let req = VNRecognizeTextRequest()
req.recognitionLanguages = langs
req.recognitionLevel = .accurate
req.usesLanguageCorrection = true
let handler = VNImageRequestHandler(cgImage: cg, options: [:])
do { try handler.perform([req]) } catch { print("ocr error: \(error)"); exit(1) }
for obs in req.results ?? [] {
    if let cand = obs.topCandidates(1).first {
        print(String(format: "%.3f\t%@", cand.confidence, cand.string))
    }
}
