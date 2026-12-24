import 'package:flutter/material.dart';
import 'package:webview_flutter/webview_flutter.dart';

class StorefrontView extends StatefulWidget {
  const StorefrontView({super.key, required this.uri, required this.active});

  final Uri uri;
  final bool active;

  @override
  State<StorefrontView> createState() => _StorefrontViewState();
}

class _StorefrontViewState extends State<StorefrontView> {
  WebViewController? _controller;
  bool _loading = true;
  bool _failed = false;
  bool _canGoBack = false;

  @override
  void initState() {
    super.initState();
    if (WebViewPlatform.instance == null) return;
    _controller = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setNavigationDelegate(NavigationDelegate(
        onNavigationRequest: (request) {
          final destination = Uri.tryParse(request.url);
          final permitted = destination != null &&
              destination.hasAuthority &&
              destination.userInfo.isEmpty &&
              (destination.scheme == 'https' ||
                  (destination.scheme == 'http' &&
                      destination.origin == widget.uri.origin));
          return permitted
              ? NavigationDecision.navigate
              : NavigationDecision.prevent;
        },
        onPageStarted: (_) {
          if (!mounted) return;
          setState(() {
            _loading = true;
            _failed = false;
          });
        },
        onPageFinished: (_) async {
          final canGoBack = await _controller!.canGoBack();
          if (!mounted) return;
          setState(() {
            _loading = false;
            _canGoBack = canGoBack;
          });
        },
        onWebResourceError: (error) {
          if (mounted && error.isForMainFrame == true) {
            setState(() {
              _loading = false;
              _failed = true;
            });
          }
        },
      ))
      ..loadRequest(widget.uri);
  }

  @override
  void didUpdateWidget(covariant StorefrontView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.uri != oldWidget.uri) _controller?.loadRequest(widget.uri);
  }

  @override
  Widget build(BuildContext context) {
    final controller = _controller;
    if (controller == null) {
      return const Center(
          child: Text('Discover more is available on Android and iOS.'));
    }
    return PopScope(
      canPop: !widget.active || !_canGoBack,
      onPopInvokedWithResult: (didPop, _) {
        if (widget.active && !didPop && _canGoBack) controller.goBack();
      },
      child: Stack(
        children: [
          Positioned.fill(child: WebViewWidget(controller: controller)),
          if (_loading) const LinearProgressIndicator(),
          if (_failed)
            Positioned.fill(
                child: Material(
              child: Center(
                  child: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Text(
                        'Could not reach the Lily store. Connect to the store’s local network and retry.',
                        textAlign: TextAlign.center),
                    const SizedBox(height: 12),
                    FilledButton(
                        onPressed: () => controller.loadRequest(widget.uri),
                        child: const Text('Retry')),
                  ],
                ),
              )),
            )),
        ],
      ),
    );
  }
}
