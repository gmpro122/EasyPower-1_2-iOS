import Foundation
import Network
import CryptoKit
import Darwin

/// Nederlands of Engels, naar de taal van het toestel.
func T(_ nl: String, _ en: String) -> String {
    (Locale.preferredLanguages.first ?? "en").hasPrefix("nl") ? nl : en
}

/// Wat de pc meldt bij elke verbinding (zie pc/core.py).
struct Hello {
    var name: String
    var mac: String
    var nonce: String
    var enabled: Bool
    var actions: Set<String>
    var timerAction: String?
    var timerLeft: Int
}

/// Zorgt dat een continuation precies één keer wordt hervat.
private final class Gate<V> {
    private let lock = NSLock()
    private var done = false
    private let cont: CheckedContinuation<V, Never>
    init(_ c: CheckedContinuation<V, Never>) { cont = c }
    var isDone: Bool { lock.lock(); defer { lock.unlock() }; return done }
    @discardableResult func finish(_ v: V) -> Bool {
        lock.lock()
        if done { lock.unlock(); return false }
        done = true
        lock.unlock()
        cont.resume(returning: v)
        return true
    }
}

/// Kleine TCP-verbinding die regels (eindigend op \n) leest en schrijft.
private final class LineConn {
    private let conn: NWConnection
    private var buffer = Data()
    private let bufLock = NSLock()

    init?(host: String, port: Int) {
        guard let p = NWEndpoint.Port(rawValue: UInt16(clamping: port)) else { return nil }
        conn = NWConnection(host: NWEndpoint.Host(host), port: p, using: .tcp)
    }

    func connect(timeout: TimeInterval) async -> Bool {
        await withCheckedContinuation { (cont: CheckedContinuation<Bool, Never>) in
            let gate = Gate<Bool>(cont)
            conn.stateUpdateHandler = { [weak self] st in
                switch st {
                case .ready: gate.finish(true)
                case .failed, .cancelled, .waiting:
                    if gate.finish(false) { self?.conn.cancel() }
                default: break
                }
            }
            conn.start(queue: .global())
            DispatchQueue.global().asyncAfter(deadline: .now() + timeout) { [weak self] in
                if gate.finish(false) { self?.conn.cancel() }
            }
        }
    }

    private func popLine() -> String? {
        bufLock.lock(); defer { bufLock.unlock() }
        guard let i = buffer.firstIndex(of: 0x0A) else { return nil }
        let line = buffer.subdata(in: buffer.startIndex..<i)
        buffer.removeSubrange(buffer.startIndex...i)
        return String(data: line, encoding: .utf8)
    }

    func readLine(timeout: TimeInterval) async -> String? {
        if let l = popLine() { return l }
        return await withCheckedContinuation { (cont: CheckedContinuation<String?, Never>) in
            let gate = Gate<String?>(cont)
            func receive() {
                conn.receive(minimumIncompleteLength: 1, maximumLength: 4096) { [weak self] data, _, isComplete, error in
                    guard let self = self else { gate.finish(nil); return }
                    if let d = data, !d.isEmpty {
                        self.bufLock.lock(); self.buffer.append(d); self.bufLock.unlock()
                    }
                    if let l = self.popLine() { gate.finish(l); return }
                    if error != nil || isComplete { gate.finish(nil); return }
                    if !gate.isDone { receive() }
                }
            }
            receive()
            DispatchQueue.global().asyncAfter(deadline: .now() + timeout) { [weak self] in
                if gate.finish(nil) { self?.conn.cancel() }
            }
        }
    }

    func send(_ text: String) async -> Bool {
        await withCheckedContinuation { (cont: CheckedContinuation<Bool, Never>) in
            conn.send(content: Data(text.utf8), completion: .contentProcessed { err in
                cont.resume(returning: err == nil)
            })
        }
    }

    func close() { conn.cancel() }
}

enum Net {
    static let port = 5050
    private static let oldActions: Set<String> = ["shutdown", "restart", "sleep", "lock"]

    static func parseHello(_ line: String?) -> Hello? {
        guard let line = line, let data = line.data(using: .utf8),
              let j = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              (j["app"] as? String) == "easypower" else { return nil }
        let actions: Set<String>
        if let arr = j["actions"] as? [String] { actions = Set(arr) } else { actions = oldActions }
        let t = j["timer"] as? [String: Any]
        let ta = (t?["action"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let left = (t?["left"] as? NSNumber)?.intValue ?? 0
        return Hello(
            name: j["name"] as? String ?? "", mac: j["mac"] as? String ?? "",
            nonce: j["nonce"] as? String ?? "", enabled: j["enabled"] as? Bool ?? true,
            actions: actions, timerAction: ta, timerLeft: left)
    }

    /// Statuscheck: geeft iets terug als de pc-app bereikbaar is, anders nil.
    static func hello(ip: String, port: Int, timeout: TimeInterval) async -> Hello? {
        guard let c = LineConn(host: ip, port: port) else { return nil }
        defer { c.close() }
        guard await c.connect(timeout: timeout) else { return nil }
        return parseHello(await c.readLine(timeout: timeout))
    }

    /// HMAC-SHA256 (sleutel = pincode, bericht = "nonce:cmd") als hex met kleine letters. Zelfde als pc/core.py.
    static func hmacHex(pin: String, nonce: String, cmd: String) -> String {
        let key = SymmetricKey(data: Data(pin.utf8))
        let mac = HMAC<SHA256>.authenticationCode(for: Data("\(nonce):\(cmd)".utf8), using: key)
        return mac.map { String(format: "%02x", $0) }.joined()
    }

    /// Geeft "ok" of een foutcode: pin, paused, disabled, locked, unknown, nouser, bad, offline, error.
    static func command(ip: String, port: Int, pin: String, cmd: String) async -> String {
        if pin.isEmpty { return "pin" }
        guard let c = LineConn(host: ip, port: port) else { return "error" }
        defer { c.close() }
        guard await c.connect(timeout: 2.5) else { return "offline" }
        guard let h = parseHello(await c.readLine(timeout: 5)) else { return "error" }
        let req: [String: String] = ["cmd": cmd, "sig": hmacHex(pin: pin, nonce: h.nonce, cmd: cmd)]
        guard let body = try? JSONSerialization.data(withJSONObject: req),
              let s = String(data: body, encoding: .utf8) else { return "error" }
        guard await c.send(s + "\n") else { return "offline" }
        // een foute pincode wordt door de pc bewust 1 seconde vertraagd
        guard let reply = await c.readLine(timeout: 5),
              let rd = reply.data(using: .utf8),
              let j = try? JSONSerialization.jsonObject(with: rd) as? [String: Any] else { return "error" }
        if (j["ok"] as? Bool) == true { return "ok" }
        return j["err"] as? String ?? "error"
    }

    // ---- Wake-on-LAN ---------------------------------------------------------------------- //

    static func parseMac(_ mac: String) -> [UInt8]? {
        let parts = mac.trimmingCharacters(in: .whitespaces).split(whereSeparator: { $0 == ":" || $0 == "-" }).map(String.init)
        guard parts.count == 6 else { return nil }
        var out: [UInt8] = []
        for p in parts {
            guard p.count == 2, let v = UInt8(p, radix: 16) else { return nil }
            out.append(v)
        }
        return out
    }

    /// 6 x 0xFF gevolgd door 16 x het MAC-adres (102 bytes).
    static func magicPacket(_ mac: [UInt8]) -> [UInt8] {
        var p = [UInt8](repeating: 0xFF, count: 6)
        for _ in 0..<16 { p += mac }
        return p
    }

    private static func sendUDP(_ packet: [UInt8], to host: String, port: UInt16) -> Bool {
        let fd = socket(AF_INET, SOCK_DGRAM, 0)
        if fd < 0 { return false }
        defer { Darwin.close(fd) }
        var yes: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_BROADCAST, &yes, socklen_t(MemoryLayout<Int32>.size))
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = port.bigEndian
        guard inet_pton(AF_INET, host, &addr.sin_addr) == 1 else { return false }
        let n = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                sendto(fd, packet, packet.count, 0, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return n == packet.count
    }

    /// Broadcast-adres van het wifi-netwerk (en0), bijv. 192.168.1.255, of nil.
    static func directedBroadcast() -> String? {
        var list: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&list) == 0, let first = list else { return nil }
        defer { freeifaddrs(list) }
        var p: UnsafeMutablePointer<ifaddrs>? = first
        while let cur = p {
            defer { p = cur.pointee.ifa_next }
            guard String(cString: cur.pointee.ifa_name) == "en0",
                  let a = cur.pointee.ifa_addr, a.pointee.sa_family == sa_family_t(AF_INET),
                  let m = cur.pointee.ifa_netmask else { continue }
            let ip = a.withMemoryRebound(to: sockaddr_in.self, capacity: 1) { $0.pointee.sin_addr.s_addr }
            let mask = m.withMemoryRebound(to: sockaddr_in.self, capacity: 1) { $0.pointee.sin_addr.s_addr }
            var bc = in_addr(s_addr: (ip & mask) | ~mask)
            var buf = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
            guard inet_ntop(AF_INET, &bc, &buf, socklen_t(INET_ADDRSTRLEN)) != nil else { return nil }
            return String(cString: buf)
        }
        return nil
    }

    /// Stuurt het wekpakket 3x naar alle bekende broadcast-adressen (poort 9 en 7).
    /// True als minstens één verzending gelukt is. Dit zegt NIET dat de pc wakker wordt.
    static func wake(mac: String, qrBroadcast: String) async -> Bool {
        guard let bytes = parseMac(mac) else { return false }
        let packet = magicPacket(bytes)
        var targets = ["255.255.255.255"]
        if !qrBroadcast.isEmpty { targets.append(qrBroadcast) }
        if let d = directedBroadcast() { targets.append(d) }
        targets = Array(NSOrderedSet(array: targets)) as? [String] ?? targets
        var sent = false
        for _ in 0..<3 {
            for t in targets {
                for port: UInt16 in [9, 7] {
                    if sendUDP(packet, to: t, port: port) { sent = true }
                }
            }
            try? await Task.sleep(nanoseconds: 200_000_000)
        }
        return sent
    }
}
