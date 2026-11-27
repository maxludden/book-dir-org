// BookStatusPanel — a notification-style card showing which of a book folder's
// five files are present.
//
// Launched by book_dir_org (Python) once a book folder has been organized:
//
//   book-status-panel --payload '<json>'                 show the floating card
//   book-status-panel --payload '<json>' --snapshot out.png [--dark]
//                                                        render the card to a PNG
//
// Payload JSON:
//   { "title": "...", "subtitle": "...", "folder": "/path/or/null",
//     "complete": true, "timeout": 8,
//     "items": [ { "role": "ebook", "label": "Ebook", "present": true }, ... ] }
//
// Present files are drawn as completed tiles in a calm, smooth gradient of the
// role's colour with a check badge. Missing files are hollow tiles with a
// vibrant, gently pulsing dashed outline in the role's colour.
//
// The card sits in the top-right corner of the display under the pointer, like a
// system notification. It dismisses itself after 4 s (6 s when files are missing),
// pauses that while hovered, and reveals the book folder in Finder on click.

import AppKit
import SwiftUI

// MARK: - Payload

struct Payload: Decodable {
    struct Item: Decodable, Identifiable {
        let role: String
        let label: String
        let present: Bool
        var id: String { role }
    }

    let title: String
    let subtitle: String
    let folder: String?
    let complete: Bool
    let timeout: Double?
    let items: [Item]
}

// MARK: - Per-role styling

/// Colours and symbol for one file role.
struct RoleStyle {
    let symbol: String
    /// Soft gradient stops for a completed tile.
    let calm: [Color]
    /// Saturated colour for a missing tile's outline, icon and label.
    let vivid: Color
    /// Deeper shade used for the check mark on a completed tile.
    let deep: Color

    /// Builds a style from a single hue so every role stays internally harmonious.
    init(symbol: String, hue: Double) {
        self.symbol = symbol
        calm = [
            Color(hue: hue - 0.02, saturation: 0.30, brightness: 0.97),
            Color(hue: hue + 0.02, saturation: 0.55, brightness: 0.82),
        ]
        vivid = Color(hue: hue, saturation: 0.95, brightness: 1.0)
        deep = Color(hue: hue, saturation: 0.75, brightness: 0.62)
    }

    static func forRole(_ role: String) -> RoleStyle {
        switch role {
        case "ebook": RoleStyle(symbol: "book.closed.fill", hue: 0.60)  // blue
        case "ebook_cover": RoleStyle(symbol: "photo.fill", hue: 0.76)  // violet
        case "audiobook": RoleStyle(symbol: "headphones", hue: 0.07)  // orange
        case "audiobook_cover": RoleStyle(symbol: "opticaldisc.fill", hue: 0.93)  // pink
        case "readaloud": RoleStyle(symbol: "waveform", hue: 0.44)  // green
        default: RoleStyle(symbol: "doc.fill", hue: 0.0)
        }
    }

    /// An SF Symbol name that exists on this system (falls back to a document).
    var safeSymbol: String {
        NSImage(systemSymbolName: symbol, accessibilityDescription: nil) == nil ? "doc.fill" : symbol
    }
}

// MARK: - Views

/// One file-role tile: completed (gradient + check) or missing (vibrant outline).
struct RoleTile: View {
    let item: Payload.Item
    let animate: Bool

    @State private var pulse = false

    private var style: RoleStyle { .forRole(item.role) }
    private let shape = RoundedRectangle(cornerRadius: 15, style: .continuous)

    var body: some View {
        VStack(spacing: 6) {
            ZStack(alignment: .topTrailing) {
                tile
                if item.present { checkBadge.offset(x: 6, y: -6) }
            }
            .frame(width: 58, height: 58)

            // A fixed two-line label area keeps every tile's status line aligned,
            // whether its label wraps ("Audiobook Cover") or not ("Ebook").
            Text(item.label)
                .font(.system(size: 10.5, weight: .semibold))
                .multilineTextAlignment(.center)
                .lineLimit(2)
                .frame(height: 28, alignment: .center)
                .foregroundStyle(item.present ? AnyShapeStyle(.primary) : AnyShapeStyle(style.vivid))
            Text(item.present ? "Complete" : "Missing")
                .font(.system(size: 9, weight: .medium))
                .foregroundStyle(item.present ? AnyShapeStyle(.secondary) : AnyShapeStyle(style.vivid.opacity(0.9)))
        }
        .frame(width: 68, alignment: .top)
        .onAppear {
            guard animate, !item.present else { return }
            withAnimation(.easeInOut(duration: 1.2).repeatForever(autoreverses: true)) { pulse = true }
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(item.label), \(item.present ? "complete" : "missing")")
    }

    @ViewBuilder private var tile: some View {
        if item.present {
            shape
                .fill(LinearGradient(colors: style.calm, startPoint: .topLeading, endPoint: .bottomTrailing))
                .overlay(shape.strokeBorder(.white.opacity(0.35), lineWidth: 0.75))
                .overlay(
                    Image(systemName: style.safeSymbol)
                        .font(.system(size: 22, weight: .semibold))
                        .foregroundStyle(.white)
                        .shadow(color: style.deep.opacity(0.35), radius: 1.5, y: 1)
                )
                .shadow(color: style.deep.opacity(0.25), radius: 4, y: 2)
        } else {
            shape
                .fill(style.vivid.opacity(0.07))
                .overlay(
                    shape.strokeBorder(
                        style.vivid,
                        style: StrokeStyle(lineWidth: 2.5, lineCap: .round, dash: [6, 4.5])
                    )
                )
                .overlay(
                    Image(systemName: style.safeSymbol)
                        .font(.system(size: 22, weight: .semibold))
                        .foregroundStyle(style.vivid)
                        .opacity(0.9)
                )
                .shadow(color: style.vivid.opacity(pulse ? 0.75 : 0.35), radius: pulse ? 9 : 4)
        }
    }

    private var checkBadge: some View {
        Image(systemName: "checkmark.circle.fill")
            .font(.system(size: 18, weight: .bold))
            .symbolRenderingMode(.palette)
            .foregroundStyle(style.deep, .white)
            .background(Circle().fill(.white).padding(2))
            .shadow(color: .black.opacity(0.18), radius: 1.5, y: 1)
    }
}

/// Behind-window blur, matching system notification banners.
struct VisualEffect: NSViewRepresentable {
    func makeNSView(context: Context) -> NSVisualEffectView {
        let view = NSVisualEffectView()
        view.material = .popover
        view.blendingMode = .behindWindow
        view.state = .active
        return view
    }

    func updateNSView(_ nsView: NSVisualEffectView, context: Context) {}
}

/// The whole card: header, five role tiles, and a hint line.
struct StatusCard: View {
    let payload: Payload
    /// Snapshots can't capture behind-window blur, so they use a solid background.
    var snapshot = false
    var onOpen: () -> Void = {}
    var onClose: () -> Void = {}

    @State private var hovering = false
    private let shape = RoundedRectangle(cornerRadius: 20, style: .continuous)

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            header
            HStack(alignment: .top, spacing: 6) {
                ForEach(payload.items) { RoleTile(item: $0, animate: !snapshot) }
            }
            .frame(maxWidth: .infinity)
            if payload.folder != nil {
                Text("Click to show the folder in Finder")
                    .font(.system(size: 10))
                    .foregroundStyle(.tertiary)
                    .frame(maxWidth: .infinity)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
        .frame(width: 400)
        .background {
            if snapshot {
                shape.fill(Color(nsColor: .windowBackgroundColor))
            } else {
                VisualEffect().clipShape(shape)
            }
        }
        .overlay(shape.strokeBorder(Color.primary.opacity(0.08), lineWidth: 0.5))
        .clipShape(shape)
        .contentShape(shape)
        .onTapGesture(perform: onOpen)
        .onHover { hovering = $0 }
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: payload.complete ? "checkmark.seal.fill" : "exclamationmark.circle.fill")
                .font(.system(size: 22))
                .symbolRenderingMode(.hierarchical)
                .foregroundStyle(payload.complete ? Color(hue: 0.44, saturation: 0.6, brightness: 0.75) : .orange)
            VStack(alignment: .leading, spacing: 2) {
                Text(payload.title).font(.system(size: 13, weight: .semibold))
                Text(payload.subtitle)
                    .font(.system(size: 12))
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
            }
            Spacer(minLength: 0)
            Button(action: onClose) {
                Image(systemName: "xmark.circle.fill")
                    .font(.system(size: 15))
                    .symbolRenderingMode(.hierarchical)
                    .foregroundStyle(.secondary)
            }
            .buttonStyle(.plain)
            .opacity(hovering || snapshot ? 1 : 0.0)
            .accessibilityLabel("Close")
        }
    }
}

// MARK: - Panel window

/// Shows the card in a borderless, non-activating panel at the top right.
@MainActor
final class PanelController: NSObject, NSApplicationDelegate {
    private let payload: Payload
    private var panel: NSPanel?
    private var hovered = false
    private var dismissWork: DispatchWorkItem?

    init(payload: Payload) {
        self.payload = payload
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let card = StatusCard(
            payload: payload,
            onOpen: { [weak self] in self?.openFolder() },
            onClose: { [weak self] in self?.dismiss() }
        )
        .onHover { [weak self] inside in self?.hoverChanged(inside) }

        let hosting = NSHostingView(rootView: card)
        let size = hosting.fittingSize
        // Show on the display the user is working on (the one under the pointer),
        // inset from its top-right corner and never past its edges.
        let mouse = NSEvent.mouseLocation
        let screen = NSScreen.screens.first { NSMouseInRect(mouse, $0.frame, false) }
            ?? NSScreen.main ?? NSScreen.screens[0]
        let visible = screen.visibleFrame
        let margin: CGFloat = 12
        let origin = NSPoint(
            x: max(visible.minX + margin, visible.maxX - size.width - margin),
            y: max(visible.minY + margin, visible.maxY - size.height - margin)
        )
        let finalFrame = NSRect(origin: origin, size: size)

        let panel = NSPanel(
            contentRect: NSRect(origin: origin, size: size),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.level = .statusBar
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.hidesOnDeactivate = false
        panel.isMovableByWindowBackground = false
        panel.contentView = hosting
        self.panel = panel

        // Slide in from the right, like a notification banner. Window origins
        // only animate through setFrame(_:display:), and the final frame is set
        // again on completion so the card can never be left part-way off screen.
        panel.alphaValue = 0
        panel.setFrame(finalFrame.offsetBy(dx: 24, dy: 0), display: false)
        panel.orderFrontRegardless()
        NSAnimationContext.runAnimationGroup { context in
            context.duration = 0.3
            context.timingFunction = CAMediaTimingFunction(name: .easeOut)
            panel.animator().alphaValue = 1
            panel.animator().setFrame(finalFrame, display: true)
        } completionHandler: {
            MainActor.assumeIsolated {
                panel.setFrame(finalFrame, display: true)
                if ProcessInfo.processInfo.environment["BOOK_STATUS_PANEL_DEBUG"] != nil {
                    FileHandle.standardError.write(Data("panel \(panel.frame) visible \(visible)\n".utf8))
                }
            }
        }
        scheduleDismiss()
    }

    private func scheduleDismiss() {
        dismissWork?.cancel()
        let work = DispatchWorkItem { [weak self] in
            MainActor.assumeIsolated {
                guard let self, !self.hovered else { return }
                self.dismiss()
            }
        }
        dismissWork = work
        let delay = payload.timeout ?? (payload.complete ? 4 : 6)
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    private func hoverChanged(_ inside: Bool) {
        hovered = inside
        if !inside { scheduleDismiss() }
    }

    private func openFolder() {
        if let folder = payload.folder {
            NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: folder)])
        }
        dismiss()
    }

    private func dismiss() {
        guard let panel else { return NSApp.terminate(nil) }
        NSAnimationContext.runAnimationGroup { context in
            context.duration = 0.25
            panel.animator().alphaValue = 0
        } completionHandler: {
            MainActor.assumeIsolated { NSApp.terminate(nil) }
        }
    }
}

// MARK: - Snapshot

@MainActor
func renderSnapshot(_ payload: Payload, to path: String, dark: Bool) -> Int32 {
    let card = StatusCard(payload: payload, snapshot: true)
        .padding(24)
        .background(dark ? Color(white: 0.12) : Color(white: 0.86))
        .environment(\.colorScheme, dark ? .dark : .light)
    let renderer = ImageRenderer(content: card)
    renderer.scale = 2
    guard
        let image = renderer.cgImage,
        let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])
    else {
        FileHandle.standardError.write(Data("Could not render snapshot\n".utf8))
        return 1
    }
    do {
        try data.write(to: URL(fileURLWithPath: path))
    } catch {
        FileHandle.standardError.write(Data("Could not write \(path): \(error)\n".utf8))
        return 1
    }
    return 0
}

// MARK: - Previews

extension Payload {
    /// Sample payload for previews: `missing` lists the roles to mark as absent.
    static func sample(missing: Set<String> = []) -> Payload {
        let roles: [(role: String, label: String)] = [
            ("ebook", "Ebook"),
            ("ebook_cover", "Ebook Cover"),
            ("audiobook", "Audiobook"),
            ("audiobook_cover", "Audiobook Cover"),
            ("readaloud", "Readaloud"),
        ]
        return Payload(
            title: "Project Hail Mary",
            subtitle: "Andy Weir",
            folder: "/Users/Shared",
            complete: missing.isEmpty,
            timeout: nil,
            items: roles.map { Item(role: $0.role, label: $0.label, present: !missing.contains($0.role)) }
        )
    }
}

// Previews use the solid snapshot background, since behind-window blur
// doesn't render in the canvas.
#Preview("Incomplete") {
    StatusCard(payload: .sample(missing: ["audiobook_cover", "readaloud"]), snapshot: true)
        .padding(24)
}

#Preview("Complete") {
    StatusCard(payload: .sample(), snapshot: true)
        .padding(24)
}

// MARK: - Entry point

@main
enum BookStatusPanel {
    static func main() {
        let args = CommandLine.arguments
        func value(after flag: String) -> String? {
            guard let index = args.firstIndex(of: flag), index + 1 < args.count else { return nil }
            return args[index + 1]
        }

        guard let json = value(after: "--payload") else {
            FileHandle.standardError.write(Data("usage: book-status-panel --payload JSON [--snapshot PNG [--dark]]\n".utf8))
            exit(2)
        }
        let payload: Payload
        do {
            payload = try JSONDecoder().decode(Payload.self, from: Data(json.utf8))
        } catch {
            FileHandle.standardError.write(Data("Invalid payload: \(error)\n".utf8))
            exit(2)
        }

        MainActor.assumeIsolated {
            if let snapshotPath = value(after: "--snapshot") {
                exit(renderSnapshot(payload, to: snapshotPath, dark: args.contains("--dark")))
            }
            let app = NSApplication.shared
            app.setActivationPolicy(.accessory)
            let controller = PanelController(payload: payload)
            app.delegate = controller
            app.run()
        }
    }
}
