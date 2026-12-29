import Foundation
import Vision
for file in CommandLine.arguments.dropFirst() {
  autoreleasepool {
    let path = URL(fileURLWithPath:file)
    let out = path.deletingPathExtension().appendingPathExtension("json")

    let r = VNRecognizeTextRequest()
    r.recognitionLevel = .accurate
    r.recognitionLanguages=["zh-Hans","en-US"]
    r.usesLanguageCorrection = false
    r.minimumTextHeight = 0.010
    do {
      try VNImageRequestHandler(url:path,options:[:]).perform([r])
      var rows = [[String:Any]]()
      for o in r.results ?? [] {
        guard let rec = o.topCandidates(1).first else {continue}
        let b=o.boundingBox
        rows.append(["s":rec.string,"c":rec.confidence,"x":b.minX,"y":1-b.maxY,"w":b.width,"h":b.height])
      }
      try JSONSerialization.data(withJSONObject:rows,options:[.sortedKeys]).write(to:out)
    } catch {print(error); exit(1)}
  }
}
