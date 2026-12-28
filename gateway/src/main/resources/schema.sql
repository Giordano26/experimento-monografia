-- SPEC 5.4
CREATE TABLE IF NOT EXISTS pagamento (
  id_pagamento   varchar(80) PRIMARY KEY,
  valor_centavos bigint      NOT NULL CHECK (valor_centavos > 0),
  estado         varchar(16) NOT NULL
    CHECK (estado IN ('RECEBIDO','AUTORIZADO','NAO_COBRADO','DESCONHECIDO')),
  codigo         varchar(24),
  tentativas     smallint    NOT NULL DEFAULT 0,
  recebido_ns    bigint      NOT NULL,
  finalizado_ns  bigint
);
