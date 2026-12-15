// Rasterize page 1 of a PDF at a given PPI to PNG and JPEG (macOS CoreGraphics, no extra installs).
//   swift pdf_to_image.swift in.pdf out_basename [ppi=250] [jpeg_quality=0.92]
import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

let a = CommandLine.arguments
guard a.count >= 3, let doc = CGPDFDocument(URL(fileURLWithPath: a[1]) as CFURL), let page = doc.page(at: 1) else {
    print("usage: swift pdf_to_image.swift in.pdf out_basename [ppi] [jpeg_quality]"); exit(1)
}
let ppi = a.count > 3 ? Double(a[3])! : 250
let q = a.count > 4 ? Double(a[4])! : 0.92
let box = page.getBoxRect(.mediaBox)
let scale = ppi / 72.0
let w = Int((box.width * scale).rounded()), h = Int((box.height * scale).rounded())
let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                    space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
ctx.interpolationQuality = .high
ctx.scaleBy(x: scale, y: scale)
ctx.translateBy(x: -box.origin.x, y: -box.origin.y)
ctx.drawPDFPage(page)
let img = ctx.makeImage()!

func write(_ path: String, _ type: UTType, _ props: [CFString: Any]) {
    let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL, type.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dst, img, (props.merging([kCGImagePropertyDPIWidth: ppi, kCGImagePropertyDPIHeight: ppi]) { $1 }) as CFDictionary)
    CGImageDestinationFinalize(dst)
}
write(a[2] + ".png", .png, [:])
write(a[2] + ".jpg", .jpeg, [kCGImageDestinationLossyCompressionQuality: q])
print("\(w) x \(h) px at \(Int(ppi)) PPI (\(String(format: "%.2f", box.width / 72)) x \(String(format: "%.2f", box.height / 72)) in)")
