/// Pengelolaan katalog format dan room draft yang benar-benar tersimpan di Core.
library;

import 'package:flutter/material.dart';
import '../../core/api/api_models.dart';
import '../report_formats/report_format_reference.dart';
import 'studio_repository.dart';

/// Menampilkan dua daftar terpisah tanpa membuat room saat layar dibuka.
class FormatManagerScreen extends StatefulWidget {
  /// Mengikat aksi navigasi ke layar Studio nyata di composition root.
  const FormatManagerScreen({
    super.key,
    required this.repository,
    required this.onCreate,
    required this.onOpenRoom,
    required this.onOpenFormat,
  });
  final StudioRepository repository;
  final Future<void> Function() onCreate;
  final Future<void> Function(String) onOpenRoom;
  final Future<void> Function(ReportFormatOption) onOpenFormat;

  @override
  State<FormatManagerScreen> createState() => _FormatManagerScreenState();
}

class _FormatManagerScreenState extends State<FormatManagerScreen> {
  List<ReportFormatOption> _formats = [];
  final List<Map<String, Object?>> _rooms = [];
  String? _formatsError;
  String? _roomsError;
  String _query = '';
  bool _loading = true;
  bool _more = false;
  bool _loadingMore = false;
  int _offset = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  /// Memuat daftar independen sehingga satu kegagalan tidak menyembunyikan lainnya.
  Future<void> _load() async {
    setState(() => _loading = true);
    final results = await Future.wait<Object>([
      widget.repository.catalog(),
      widget.repository.rooms(),
    ]);
    if (!mounted) return;
    final formats = results[0] as ApiResult<List<ReportFormatOption>>;
    final rooms = results[1] as ApiResult<List<Map<String, Object?>>>;
    setState(() {
      _loading = false;
      _formatsError = formats.isSuccess
          ? null
          : 'Your formats could not be loaded.';
      _roomsError = rooms.isSuccess ? null : 'Your drafts could not be loaded.';
      if (formats.isSuccess) {
        _formats = formats.value!
            .where((item) => item.reference.identity.isCustom)
            .toList();
      }
      if (rooms.isSuccess) {
        _rooms
          ..clear()
          ..addAll(rooms.value!);
        _offset = rooms.value!.length;
        _more = rooms.value!.length == 30;
      }
    });
  }

  /// Menambahkan halaman tanpa menggandakan room yang bergeser urutannya.
  Future<void> _loadMore() async {
    if (_loadingMore) return;
    setState(() => _loadingMore = true);
    final result = await widget.repository.rooms(offset: _offset);
    if (!mounted) return;
    setState(() {
      _loadingMore = false;
      if (result.isSuccess) {
        final known = _rooms.map((item) => item['id']).toSet();
        _rooms.addAll(result.value!.where((item) => known.add(item['id'])));
        _offset += result.value!.length;
        _more = result.value!.length == 30 && _offset <= 10000;
        _roomsError = null;
      } else {
        _roomsError = 'More drafts could not be loaded. Try again.';
      }
    });
  }

  /// Menggunakan nama tersimpan tanpa menampilkan UUID sebagai judul pengguna.
  String _name(Map<String, Object?> room) =>
      room['name'] is String && (room['name'] as String).trim().isNotEmpty
      ? room['name'] as String
      : 'Untitled format';

  /// Menyediakan state kosong dan galat dengan tindakan pemulihan nyata.
  Widget _notice(String text, {bool retry = false}) => Padding(
    padding: const EdgeInsets.all(24),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(text, textAlign: TextAlign.center),
        if (retry) TextButton(onPressed: _load, child: const Text('Try again')),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    final formats = _formats
        .where((item) => item.name.toLowerCase().contains(_query))
        .toList();
    final drafts = _rooms
        .where(
          (room) =>
              room['state'] != 'published' &&
              _name(room).toLowerCase().contains(_query),
        )
        .toList();
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('My formats'),
          bottom: const TabBar(
            tabs: [
              Tab(text: 'Formats'),
              Tab(text: 'Drafts'),
            ],
          ),
        ),
        body: SafeArea(
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
                child: TextField(
                  decoration: const InputDecoration(
                    prefixIcon: Icon(Icons.search),
                    hintText: 'Search loaded formats and drafts',
                  ),
                  onChanged: (value) =>
                      setState(() => _query = value.trim().toLowerCase()),
                ),
              ),
              Expanded(
                child: _loading
                    ? const Center(child: CircularProgressIndicator())
                    : TabBarView(
                        children: [
                          RefreshIndicator(
                            onRefresh: _load,
                            child: ListView(
                              physics: const AlwaysScrollableScrollPhysics(),
                              padding: const EdgeInsets.all(16),
                              children: [
                                if (_formatsError != null)
                                  _notice(_formatsError!, retry: true),
                                if (formats.isEmpty && _formatsError == null)
                                  _notice(
                                    _query.isEmpty
                                        ? 'Create a format that explains research the way you need.'
                                        : 'No matching formats.',
                                  ),
                                for (final item in formats)
                                  Card(
                                    child: ListTile(
                                      title: Text(item.name),
                                      subtitle: const Text(
                                        'Custom report format',
                                      ),
                                      trailing: const Icon(Icons.chevron_right),
                                      onTap: () async {
                                        await widget.onOpenFormat(item);
                                        if (mounted) await _load();
                                      },
                                    ),
                                  ),
                              ],
                            ),
                          ),
                          RefreshIndicator(
                            onRefresh: _load,
                            child: ListView(
                              physics: const AlwaysScrollableScrollPhysics(),
                              padding: const EdgeInsets.all(16),
                              children: [
                                if (_roomsError != null)
                                  _notice(_roomsError!, retry: true),
                                if (drafts.isEmpty && _roomsError == null)
                                  _notice(
                                    _query.isEmpty
                                        ? 'Your unfinished formats will appear here.'
                                        : 'No matching loaded drafts.',
                                  ),
                                for (final room in drafts)
                                  Card(
                                    child: ListTile(
                                      title: Text(_name(room)),
                                      subtitle: Text(_status(room['state'])),
                                      trailing: const Icon(Icons.chevron_right),
                                      onTap: () async {
                                        await widget.onOpenRoom(
                                          room['id'] as String,
                                        );
                                        if (mounted) await _load();
                                      },
                                    ),
                                  ),
                                if (_more)
                                  TextButton(
                                    onPressed: _loadingMore ? null : _loadMore,
                                    child: Text(
                                      _loadingMore
                                          ? 'Loading…'
                                          : 'Load more drafts',
                                    ),
                                  ),
                              ],
                            ),
                          ),
                        ],
                      ),
              ),
              Padding(
                padding: const EdgeInsets.all(16),
                child: SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    onPressed: () async {
                      await widget.onCreate();
                      if (mounted) await _load();
                    },
                    icon: const Icon(Icons.add),
                    label: const Text('Create a format'),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// Memetakan status operasional ke bahasa produk yang ringkas.
  String _status(Object? state) => switch (state) {
    'paused_quota' => 'Paused · continue when AI is available',
    'paused_provider' => 'Paused · your progress is saved',
    'preview_running' => 'Preparing an example',
    'preview_ready' => 'Example ready to review',
    'awaiting_confirmation' => 'Ready for your approval',
    _ => 'Draft',
  };
}
