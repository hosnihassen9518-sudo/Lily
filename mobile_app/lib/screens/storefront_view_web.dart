import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;

class StorefrontView extends StatelessWidget {
  const StorefrontView({super.key, required this.uri, required this.active});
  final Uri uri;
  final bool active;

  @override
  Widget build(BuildContext context) {
    if (Uri.base.scheme == 'https' && uri.scheme == 'http') {
      return const Center(
          child: Padding(
        padding: EdgeInsets.all(24),
        child: Text('Open Lily on your phone to browse the local store.',
            textAlign: TextAlign.center),
      ));
    }
    return HtmlElementView.fromTagName(
      key: ValueKey(uri),
      tagName: 'iframe',
      onElementCreated: (element) {
        final frame = element as web.HTMLIFrameElement;
        frame.src = uri.toString();
        frame.title = 'Lily storefront';
        frame.style.border = '0';
        frame.style.width = '100%';
        frame.style.height = '100%';
      },
    );
  }
}
