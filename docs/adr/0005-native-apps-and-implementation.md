# Build two native apps against one product contract

On 2026-12-20 the product owner chose Swift with SwiftUI for iOS and Kotlin with Jetpack Compose for Android. This decision sets the basis for the [implementation plan](../../SPEC.md#implementation-planning). It does not assign team members or select the rest of the stack.

## Why native apps

A shared React Native UI could reduce duplicate work. The product also needs to control notification display, location access, voice input and the return from authentication. The owner chose direct access to each platform's APIs over a shared UI. Each app needs its own build, signing and device checks. Native code does not remove OS limits. For example, [iOS can display the original alert if a notification extension times out](https://developer.apple.com/documentation/usernotifications/modifying-content-in-newly-delivered-notifications). An app must not claim safe delivery on that basis.

## How to keep the behavior consistent

AI coding agents write most of the code. People own design, verification and integration. The A–D research roles identify expertise, not automatic assignments. Separate assignments let the team build independent parts in parallel after it agrees on the shared contracts. Both apps use the same expected results so that a change to a Proposal or an approval cannot silently acquire a different meaning on one platform.

Order work by dependency and make each assignment clear enough for one coding agent to start independently. This changes neither the [full product scope](../../SPEC.md#scope-and-status) nor the [distinction between the build and later proof](0003-research-spec-build.md).
