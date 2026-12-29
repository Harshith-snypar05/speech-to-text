// ScriptLiv connector-credential KEK helper (Phase 3.2.4, plan doc SS27, OWNER APPROVED 2026-12-16).
//
// ONE identity performs every Keychain operation -- create, retrieve, and verify -- specifically because
// a real experiment (SS26.7) proved that creating an item via one process and reading it back via a
// DIFFERENT process (the Swift helper for writes, /usr/bin/security for reads) triggers an authorization
// request that hangs indefinitely in a non-interactive context, rather than failing cleanly. Using the
// same helper for everything avoids crossing that identity boundary at all.
//
// Communication contract with the Python caller (app/credentials.py::SwiftKeychainKEKStore):
//   argv:   operation ("create"|"retrieve"|"verify"), service, account -- never secret material.
//   stdin:  base64-encoded secret bytes, "create" only.
//   stdout: exactly one line of JSON, always -- `{"status":"ok", ...}` or
//           `{"status":"error","code":<string>,"osstatus":<int?>}`. Never anything else, never the
//           secret (verify's own query never requests kSecReturnData).
//   exit code: 0 whenever a well-formed JSON response was produced, success OR error -- the caller reads
//           "status" to tell them apart. Any non-zero exit means this script failed before producing a
//           trustworthy response at all (bad arguments, an uncaught runtime fault) and must be treated by
//           the caller as a malformed/untrusted response, never assumed successful.
//
// kSecAttrAccessibleWhenUnlockedThisDeviceOnly is set explicitly and unconditionally on every "create" --
// never weakened, never made conditional, never a caller-supplied parameter.

import Foundation
import Security

func emit(_ dict: [String: Any]) -> Never {
    let data = (try? JSONSerialization.data(withJSONObject: dict, options: [])) ?? Data("{\"status\":\"error\",\"code\":\"encode_failed\"}".utf8)
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data("\n".utf8))
    exit(0)
}

func emitError(_ code: String, osstatus: OSStatus? = nil) -> Never {
    var dict: [String: Any] = ["status": "error", "code": code]
    if let osstatus = osstatus {
        dict["osstatus"] = Int(osstatus)
    }
    emit(dict)
}

// GENERAL KNOWLEDGE OSStatus values, mapped to a small, fixed vocabulary the Python side switches on --
// never the raw stderr text, which this script never writes to in the first place.
func mapStatus(_ status: OSStatus) -> String {
    switch status {
    case errSecItemNotFound: return "not_found"
    case errSecAuthFailed: return "auth_failed"
    case errSecInteractionNotAllowed: return "interaction_not_allowed"
    case errSecDuplicateItem: return "duplicate_item"
    default: return "unknown"
    }
}

// kSecUseDataProtectionKeychain (investigated 2026-12-15, plan doc SS30): macOS has two Keychain backends
// -- the legacy file-based keychain (the SecItem API's own default) and the data protection keychain (the
// modern, iOS-style store). Apple's own TN3137 technical note states that `kSecAttrAccessible` requires
// the data protection keychain to be meaningfully tracked and enforced. **A real probe proved this cannot
// be used from this helper as currently invoked**: `SecItemAdd` with `kSecUseDataProtectionKeychain: true`
// failed immediately with `errSecMissingEntitlement` (-34018) -- the data protection keychain requires the
// calling process to hold a real keychain-access-groups entitlement from proper code signing/provisioning,
// which a bare, ad-hoc-signed `swift <script>.swift` process does not have (confirmed against Apple
// developer-forum guidance: "a binary with no entitlements... can't use it [the DP keychain] at all
// without code-signing setup"). **Deliberately NOT enabled here** -- using it would make the real `create`
// path fail outright, a worse state than the unenforced-but-working accessibility class this helper
// currently has. `baseQuery` remains the one shared place every operation builds its query from, so
// whatever IS common to all three can never drift apart -- it does not currently include this flag.
func baseQuery(service: String, account: String) -> [String: Any] {
    [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: service,
        kSecAttrAccount as String: account,
    ]
}

let args = CommandLine.arguments
guard args.count >= 4 else {
    emitError("invalid_arguments")
}
let operation = args[1]
let service = args[2]
let account = args[3]

switch operation {
case "create":
    let inputData = FileHandle.standardInput.readDataToEndOfFile()
    guard let b64 = String(data: inputData, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
          let secretData = Data(base64Encoded: b64), !secretData.isEmpty else {
        emitError("invalid_input")
    }
    var query = baseQuery(service: service, account: account)
    query[kSecValueData as String] = secretData
    query[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
    let status = SecItemAdd(query as CFDictionary, nil)
    if status != errSecSuccess {
        emitError(mapStatus(status), osstatus: status)
    }
    emit(["status": "ok", "operation": "create"])

case "retrieve":
    var query = baseQuery(service: service, account: account)
    query[kSecReturnData as String] = true
    var result: CFTypeRef?
    let status = SecItemCopyMatching(query as CFDictionary, &result)
    if status != errSecSuccess {
        emitError(mapStatus(status), osstatus: status)
    }
    guard let data = result as? Data else {
        emitError("unexpected_result_shape")
    }
    emit(["status": "ok", "operation": "retrieve", "value_b64": data.base64EncodedString()])

case "verify":
    // Deliberately NO kSecReturnData here -- this mode must never be able to fetch the secret itself,
    // only its own non-sensitive attributes.
    var query = baseQuery(service: service, account: account)
    query[kSecReturnAttributes as String] = true
    var result: CFTypeRef?
    let status = SecItemCopyMatching(query as CFDictionary, &result)
    if status != errSecSuccess {
        emitError(mapStatus(status), osstatus: status)
    }
    guard let attrs = result as? [String: Any] else {
        emitError("unexpected_result_shape")
    }
    // Explicit, defensive extraction -- never assume `as? String` alone is sufficient, and NEVER report a
    // bogus "unknown" as a successful verification. Three distinct, fail-closed outcomes, none of them
    // silent: the attribute is absent entirely; it is present but not a type this script recognizes
    // (reported with its real runtime type/description for diagnosis, never guessed at); or it is a
    // recognized string-like value, returned as-is. Every branch here is reachable only via `emit`/
    // `emitError`, both `Never`-returning, so `accessibleString` is always initialized by the time this
    // switch's fallthrough code runs.
    guard let rawValue = attrs[kSecAttrAccessible as String] else {
        emit(["status": "error", "code": "accessibility_attribute_missing",
              "available_keys": attrs.keys.sorted()])
    }
    let accessibleString: String
    switch rawValue {
    case let s as String:
        accessibleString = s
    case let cfStr as CFString:
        accessibleString = cfStr as String
    default:
        emit(["status": "error", "code": "accessibility_attribute_unexpected_type",
              "actual_type": String(describing: Swift.type(of: rawValue)),
              "actual_description": String(describing: rawValue)])
    }
    emit(["status": "ok", "operation": "verify", "accessible": accessibleString])

default:
    emitError("invalid_arguments")
}
