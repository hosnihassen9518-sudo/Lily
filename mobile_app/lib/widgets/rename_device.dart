import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models/device.dart';
import '../state/app_state.dart';

Future<void> renameDevice(BuildContext context, Device device) async {
  var name = device.displayName;
  final savedName = await showDialog<String>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      title: const Text('Rename device'),
      content: TextFormField(
        initialValue: name,
        autofocus: true,
        maxLength: 120,
        onChanged: (value) => name = value,
        decoration: const InputDecoration(labelText: 'Device name'),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(dialogContext),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: () {
            final value = name.trim();
            if (value.isNotEmpty) Navigator.pop(dialogContext, value);
          },
          child: const Text('Save'),
        ),
      ],
    ),
  );
  if (!context.mounted ||
      savedName == null ||
      savedName == device.displayName) {
    return;
  }
  final state = context.read<AppState>();
  try {
    await state.api.renameDevice(device.id, savedName);
    await state.refresh();
  } catch (error) {
    if (!context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
      content: Text(error.toString().replaceFirst('Exception: ', '')),
    ));
  }
}
