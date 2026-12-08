import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import 'api_exceptions.dart';

/// Injectable HTTP client talking exclusively to the FastAPI backend.
class ApiClient {
  ApiClient({
    String baseUrl = 'http://10.0.2.2:8000',
    String bearerToken = '',
    http.Client? httpClient,
    this._timeout = const Duration(seconds: 10),
  })  : _baseUrl = _normalizeBaseUrl(baseUrl),
        _bearerToken = bearerToken.trim(),
        _httpClient = httpClient ?? http.Client();

  final http.Client _httpClient;
  final Duration _timeout;
  String _baseUrl;
  String _bearerToken;

  String get baseUrl => _baseUrl;
  String get bearerToken => _bearerToken;

  void updateConfig({
    required String baseUrl,
    required String bearerToken,
  }) {
    _baseUrl = _normalizeBaseUrl(baseUrl);
    _bearerToken = bearerToken.trim();
  }

  static String _normalizeBaseUrl(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) {
      return 'http://10.0.2.2:8000';
    }
    return trimmed.replaceFirst(RegExp(r'/+$'), '');
  }

  Future<Map<String, dynamic>> getJson(
    String path, {
    Map<String, String>? queryParameters,
    bool authenticated = true,
  }) async {
    final uri = _buildUri(path, queryParameters);
    final headers = _buildHeaders(authenticated: authenticated);
    try {
      final response = await _httpClient
          .get(uri, headers: headers)
          .timeout(_timeout);
      return _decodeResponse(response);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const NetworkException(
        'Tempo limite esgotado ao contactar o backend.',
      );
    } on SocketException catch (exc) {
      throw NetworkException(
        'Falha de rede ao ligar ao backend: ${exc.message}',
      );
    } on http.ClientException catch (exc) {
      throw NetworkException('Erro HTTP ao contactar o backend: ${exc.message}');
    } catch (exc) {
      throw NetworkException('Erro inesperado de ligação: $exc');
    }
  }

  Future<Map<String, dynamic>> postJson(
    String path, {
    Map<String, dynamic>? body,
    bool authenticated = true,
  }) async {
    final uri = _buildUri(path, null);
    final headers = _buildHeaders(
      authenticated: authenticated,
      includeJsonContentType: true,
    );
    try {
      final response = await _httpClient
          .post(
            uri,
            headers: headers,
            body: body == null ? null : jsonEncode(body),
          )
          .timeout(_timeout);
      return _decodeResponse(response);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw const NetworkException(
        'Tempo limite esgotado ao contactar o backend.',
      );
    } on SocketException catch (exc) {
      throw NetworkException(
        'Falha de rede ao ligar ao backend: ${exc.message}',
      );
    } on http.ClientException catch (exc) {
      throw NetworkException('Erro HTTP ao contactar o backend: ${exc.message}');
    } catch (exc) {
      throw NetworkException('Erro inesperado de ligação: $exc');
    }
  }

  Uri _buildUri(String path, Map<String, String>? queryParameters) {
    final normalizedPath = path.startsWith('/') ? path : '/$path';
    final parsed = Uri.parse('$_baseUrl$normalizedPath');
    if (queryParameters == null || queryParameters.isEmpty) {
      return parsed;
    }
    return parsed.replace(
      queryParameters: {
        ...parsed.queryParameters,
        ...queryParameters,
      },
    );
  }

  Map<String, String> _buildHeaders({
    required bool authenticated,
    bool includeJsonContentType = false,
  }) {
    final headers = <String, String>{
      'Accept': 'application/json',
    };
    if (includeJsonContentType) {
      headers['Content-Type'] = 'application/json; charset=utf-8';
    }
    if (authenticated && _bearerToken.isNotEmpty) {
      headers['Authorization'] = 'Bearer $_bearerToken';
    }
    return headers;
  }

  Map<String, dynamic> _decodeResponse(http.Response response) {
    final statusCode = response.statusCode;
    dynamic decoded;
    if (response.body.trim().isNotEmpty) {
      try {
        decoded = jsonDecode(response.body);
      } on FormatException {
        decoded = null;
      }
    }

    if (statusCode >= 200 && statusCode < 300) {
      if (decoded is Map<String, dynamic>) {
        return decoded;
      }
      throw NetworkException(
        'Resposta JSON inválida recebida do backend (HTTP $statusCode).',
        statusCode: statusCode,
      );
    }

    final detail = _extractDetail(decoded, statusCode);
    switch (statusCode) {
      case 401:
        throw UnauthorizedException(detail);
      case 404:
        throw NotFoundException(detail);
      case 409:
        throw ConflictException(detail);
      case 503:
        throw ServiceUnavailableException(detail);
      case 400:
      case 422:
        throw BadRequestException(detail, statusCode: statusCode);
      default:
        throw NetworkException(detail, statusCode: statusCode);
    }
  }

  String _extractDetail(dynamic decoded, int statusCode) {
    if (decoded is Map<String, dynamic>) {
      final rawDetail = decoded['detail'];
      if (rawDetail is String && rawDetail.trim().isNotEmpty) {
        return rawDetail.trim();
      }
      if (rawDetail != null) {
        return rawDetail.toString();
      }
    }
    return switch (statusCode) {
      401 => 'Token de autenticação inválido ou ausente.',
      404 => 'Recurso não encontrado no backend.',
      409 => 'Conflito de estado ao processar a operação.',
      503 => 'Autenticação da API não configurada no backend (503).',
      _ => 'Erro HTTP $statusCode no backend.',
    };
  }
}
