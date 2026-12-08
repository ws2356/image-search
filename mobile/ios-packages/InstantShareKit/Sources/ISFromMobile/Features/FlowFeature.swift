//
//  FlowFeature.swift
//  ISFromMobile
//
//  Coordinator/router — owns the Route enum and shared context.
//  Transitions between child features based on delegate actions.
//  Owns @Shared(.instantShareContext) — loads shared items from extension
//  context on appear.
//
import ComposableArchitecture
import Common
import Foundation

#if os(iOS)
@Reducer
public struct FlowFeature {
    @ObservableState
    public struct State: Equatable {
        public var destination: Destination?
        
        public init(destination: Destination? = nil) {
            self.destination = destination
        }
    }

    @ObservableState
    @CasePathable
    public enum Destination: Equatable {
        case discover(DiscoverFeature.State)
        case pendingRevisit(PendingRevisitFeature.State)
        case auth(AuthFeature.State)
        case transfer(TransferFeature.State)
        case completion(CompletionFeature.State)
        case error(ErrorFeature.State)
    }

    // Action 直接嵌套，去掉了 PresentationAction 的外壳
    @CasePathable
    public enum Action {
        case onAppear
        case sharedItemsLoaded([InstantSharePayloadEnvelope])
        case sharedItemsFailed(String)
        case destination(DestinationAction)
        
        @CasePathable
        public enum DestinationAction {
            case discover(DiscoverFeature.Action)
            case pendingRevisit(PendingRevisitFeature.Action)
            case auth(AuthFeature.Action)
            case transfer(TransferFeature.Action)
            case completion(CompletionFeature.Action)
            case error(ErrorFeature.Action)
        }
    }
    
    @Dependency(\.trustSessionManager) var trustSessionManager
    @Dependency(\.instantShareExtensionContext) var extensionContext
    @Dependency(\.payloadExtractor) var payloadExtractor
    @Dependency(\.identityClient) var identityClient
    @Shared(.instantShareContext) var context

    private enum CancelID { case extract }
    
    public init() {}

    public var body: some ReducerOf<Self> {
        Reduce { state, action in
            LocalLog.debug("Flow reducer running state.destination: \(state.destination), action: \(action)")

            switch action {
            case .onAppear:
                if state.destination == nil {
                    state.destination = .discover(DiscoverFeature.State())
                }
                
                let previousFiles = context.sharedItems.fileURLs
                $context.withLock {
                    $0.isLoadingSharedItems = true
                    $0.sharedItems = .text("")
                }
                return .run { @MainActor [extensionContext, identityClient, payloadExtractor, previousFiles] send in
                    if !previousFiles.isEmpty { payloadExtractor.cleanup(previousFiles) }
                    try? await identityClient.initialize()
                    let inputItems = await extensionContext.getInputItems()
                    let envelopes = try await payloadExtractor.extract(inputItems)
                    await send(.sharedItemsLoaded(envelopes))
                } catch: { error, send in
                    await send(.sharedItemsFailed(error.localizedDescription))
                }
                .cancellable(id: CancelID.extract, cancelInFlight: true)

            case .sharedItemsLoaded(let envelopes):
                do {
                    let items = try SharedItems(envelopes: envelopes)
                    $context.withLock {
                        $0.sharedItems = items
                        $0.isLoadingSharedItems = false
                    }
                    return .none
                } catch {
                    let urls = envelopes.compactMap(\.fileURL)
                    return .run { [payloadExtractor] send in
                        if !urls.isEmpty { payloadExtractor.cleanup(urls) }
                        await send(.sharedItemsFailed(error.localizedDescription))
                    }
                }

            case .sharedItemsFailed(let message):
                $context.withLock { $0.isLoadingSharedItems = false }
                state.destination = .error(ErrorFeature.State(message: message))
                return .none

            // 🌟 匹配路径变短了，没有了 .presented
            case .destination(.discover(.delegate(.didStartPendingRevisit))):
                state.destination = .pendingRevisit(PendingRevisitFeature.State())
                return .none

            case let .destination(.discover(.delegate(.didEncounterError(message)))):
                state.destination = .error(ErrorFeature.State(message: message))
                return .none

            // 自定义取消按钮事件
            case .destination(.auth(.delegate(.authCancelled))):
                return finishSharing(cancelled: true)

            case .destination(.pendingRevisit(.delegate(.revisitSucceeded(let message)))):
                state.destination = .completion(CompletionFeature.State())
                return .none

            case .destination(.pendingRevisit(.delegate(.revisitFailed))):
                state.destination = .auth(AuthFeature.State())
                return .none

            case .destination(.auth(.delegate(.authCompleted))):
                state.destination = .transfer(TransferFeature.State())
                return .none

            case .destination(.auth(.delegate(.authFailed(let message)))):
                state.destination = .error(ErrorFeature.State(message: message))
                return .none
                
            case .destination(.transfer(.delegate(.transferSucceeded))):
                state.destination = .completion(CompletionFeature.State())
                return .none
                
            case .destination(.transfer(.delegate(.transferFailed(let message)))):
                state.destination = .error(ErrorFeature.State(message: message))
                return .none
                
            case .destination(.completion(.delegate(.done))):
                return finishSharing(cancelled: false)
                
            case .destination(.error(.delegate(.retry))):
                state.destination = .discover(DiscoverFeature.State())
                return .send(.onAppear)
                
            case .destination(.error(.delegate(.cancel))):
                return finishSharing(cancelled: true)
            default:
                return .none
            }
        }
        // 🌟 关键点：这里依然用 .ifLet 绑定，自动取消机制完好无损！
        .ifLet(\.destination, action: \.destination) {
            Scope(state: \.discover, action: \.discover) { DiscoverFeature() }
            Scope(state: \.pendingRevisit, action: \.pendingRevisit) { PendingRevisitFeature() }
            Scope(state: \.auth, action: \.auth) { AuthFeature() }
            Scope(state: \.transfer, action: \.transfer) { TransferFeature() }
            Scope(state: \.completion, action: \.completion) { CompletionFeature() }
            Scope(state: \.error, action: \.error) { ErrorFeature() }
        }
    }

    private func finishSharing(cancelled: Bool) -> Effect<Action> {
        let urls = context.sharedItems.fileURLs
        return .concatenate(
            .cancel(id: CancelID.extract),
            .run { [extensionContext, payloadExtractor] _ in
                if !urls.isEmpty { payloadExtractor.cleanup(urls) }
                if cancelled {
                    await extensionContext.cancelRequest(error: nil)
                } else {
                    await extensionContext.completeRequest()
                }
            }
        )
    }
}
#endif
