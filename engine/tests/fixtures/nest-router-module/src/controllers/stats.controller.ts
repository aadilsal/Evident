import { Controller, Get, Post } from '@nestjs/common';

@Controller('stats')
export class StatsController {
  @Get() // http://localhost:3000/admin/stats
  all() {
    return [];
  }

  @Post('reset')
  /* clears everything */
  reset() {
    return {};
  }
}
