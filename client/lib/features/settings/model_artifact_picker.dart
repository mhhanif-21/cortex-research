// Purpose: provide the production file-picker adapter for private ONNX upload.
// Boundary: it returns request-scoped bytes only and never persists a path,
// artifact payload, or model manifest on the device.

import 'package:file_picker/file_picker.dart';

import 'settings_workflow_models.dart';

class FilePickerModelArtifactPicker implements ModelArtifactPicker {
  const FilePickerModelArtifactPicker();

  @override
  Future<PickedOnnxFile?> pickOnnx() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const <String>['onnx'],
      allowMultiple: false,
      withData: true,
    );
    if (result == null || result.files.isEmpty) return null;
    final selected = result.files.first;
    final bytes = selected.bytes;
    if (bytes == null || bytes.isEmpty) {
      throw const SettingsWorkflowFailure(
        'Berkas ONNX tidak dapat dibaca secara aman dari perangkat ini.',
      );
    }
    return PickedOnnxFile(name: selected.name, bytes: bytes);
  }
}
