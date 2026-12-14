// Translates strings with Apple's on-device Translation framework (macOS 26+), no network.
//   swiftc -O tools/apple_translate.swift -o /tmp/apple_translate
//   /tmp/apple_translate en nl < in.json > out.json
// in.json: [{"id": "...", "text": "..."}]; out.json: {"id": "translation"}.
// The pair must be downloaded in System Settings → General → Language & Region → Translation Languages.
import Foundation
import Translation

@main
struct AppleTranslate {
    static func main() async throws {
        let args = CommandLine.arguments
        guard args.count == 3 else {
            FileHandle.standardError.write("usage: apple_translate <source> <target> < in.json\n".data(using: .utf8)!)
            exit(2)
        }
        let source = Locale.Language(identifier: args[1]), target = Locale.Language(identifier: args[2])
        let status = await LanguageAvailability().status(from: source, to: target)
        guard status == .installed else {
            FileHandle.standardError.write("pair \(args[1])→\(args[2]) is not installed (\(status))\n".data(using: .utf8)!)
            exit(1)
        }
        let input = try JSONDecoder().decode([[String: String]].self, from: FileHandle.standardInput.readDataToEndOfFile())
        let session = TranslationSession(installedSource: source, target: target)
        var result: [String: String] = [:]
        for chunk in stride(from: 0, to: input.count, by: 50).map({ Array(input[$0..<min($0 + 50, input.count)]) }) {
            let requests = chunk.map { TranslationSession.Request(sourceText: $0["text"]!, clientIdentifier: $0["id"]!) }
            for response in try await session.translations(from: requests) {
                if let id = response.clientIdentifier { result[id] = response.targetText }
            }
        }
        let out = try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
        FileHandle.standardOutput.write(out)
    }
}
